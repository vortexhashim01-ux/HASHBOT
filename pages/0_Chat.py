"""HASHBOT chat page.

Registered by the router in ``app.py``; it only runs for a signed-in user, and
every repository it uses is scoped to that user by ``ui.page``.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.core.approvals import ApprovalService
from hashbot.core.events import (
    ApprovalQueued,
    AssistantDelta,
    Notice,
    ToolStatus,
    TurnFailed,
    TurnFinished,
)
from hashbot.core.history import visible_text
from hashbot.core.orchestrator import Orchestrator
from hashbot.llm.client import LLMError

ctx = ui.page("Chat", ":material/chat:", page_key="chat")
settings = ctx.settings


def _ensure_conversation(ctx: ui.AppContext) -> str:
    conversations = ctx.repos.conversations.list_all()
    if not conversations:
        conversation = ctx.repos.conversations.create()
        st.session_state["conversation_id"] = conversation.id
        return conversation.id

    current = st.session_state.get("conversation_id")
    if not current or ctx.repos.conversations.get(current) is None:
        current = conversations[0].id
        st.session_state["conversation_id"] = current
    return current


def _sidebar(ctx: ui.AppContext, conversation_id: str) -> None:
    with st.sidebar:
        credential = ctx.credential_info()
        if not credential["configured"]:
            st.error("No API key: chat is disabled. Open My API Configuration.")

        if st.button(
            "New chat",
            icon=":material/add:",
            width="stretch",
            type="primary",
        ):
            conversation = ctx.repos.conversations.create()
            st.session_state["conversation_id"] = conversation.id
            st.rerun()

        # Empty chats are created as a side effect of starting the page; they are
        # noise in the list, so only chats with messages (plus the open one) show.
        conversations = ctx.repos.conversations.list_all()
        visible = [
            c
            for c in conversations
            if c.id == conversation_id or ctx.repos.messages.count(c.id) > 0
        ]
        if visible:
            st.caption("Conversations")
            # Visual wrapper only: gives the list a scroll area of its own.
            with st.container(key="hb_conv_list"):
                for conversation in visible[:12]:
                    active = conversation.id == conversation_id
                    title = " ".join((conversation.title or "Untitled chat").split())
                    label = title if len(title) <= 30 else title[:29] + "..."
                    if st.button(
                        label,
                        key=f"conv_select_{conversation.id}",
                        width="stretch",
                        type="primary" if active else "secondary",
                        help=title,
                    ):
                        st.session_state["conversation_id"] = conversation.id
                        st.rerun()

        current = ctx.repos.conversations.get(conversation_id)
        with st.popover("Chat options", icon=":material/more_horiz:", width="stretch"):
            new_title = st.text_input(
                "Title",
                value=(current.title if current else ""),
                key=f"rename_title_{conversation_id}",
            )
            if st.button(
                "Rename",
                width="stretch",
                key=f"rename_button_{conversation_id}",
            ):
                ctx.repos.conversations.rename(conversation_id, new_title)
                st.rerun()

            confirm = st.checkbox(
                "I want to delete this chat", key=f"confirm_delete_{conversation_id}"
            )
            if st.button(
                "Delete chat",
                width="stretch",
                key=f"delete_button_{conversation_id}",
                disabled=not confirm,
            ):
                ctx.repos.conversations.delete(conversation_id)
                st.session_state.pop("conversation_id", None)
                st.rerun()

        count = ui.pending_count(ctx)
        if count:
            st.warning(f"{count} action(s) waiting for approval.")
        ui.reminder_list(ctx)

        st.divider()
        if credential["configured"]:
            st.caption(
                f"Model: {credential['model']} ({credential['provider_name']})"
            )
            st.caption(f"Key: {credential['key_source_label']}")
        else:
            st.caption(f"Model provider: {credential['selected_provider_name']}")
        st.caption(f"Timezone: {settings.tz}")


def _render_history(ctx: ui.AppContext, conversation_id: str) -> None:
    for row in ctx.repos.messages.list_for(conversation_id):
        if row.role == "assistant":
            body = visible_text(row)
            tool_names = [
                block.get("name", "")
                for block in (row.blocks or [])
                if block.get("type") == "tool_use"
            ]
            if not body and not tool_names:
                continue
            with st.chat_message("assistant", avatar=":material/smart_toy:"):
                if body:
                    st.markdown(body)
                if tool_names:
                    st.caption("Used: " + ", ".join(name for name in tool_names if name))
        else:
            # Tool results are plumbing; only show real user messages.
            if row.blocks and any(block.get("type") == "tool_result" for block in row.blocks):
                continue
            if not row.content.strip():
                continue
            with st.chat_message("user", avatar=":material/person:"):
                st.markdown(row.content)


def _render_approvals(ctx: ui.AppContext, conversation_id: str) -> None:
    ctx.repos.pending.expire_due()
    actions = ctx.repos.pending.list(statuses=["pending"], conversation_id=conversation_id)
    if not actions:
        return

    st.subheader("Waiting for your approval")
    st.caption("Nothing below has run yet. Approving is the only way it can run.")
    service = ApprovalService(ctx.repos, ctx.build_registry(), ctx.settings)

    for action in actions:
        # The key only adds a CSS class; the card's behaviour is unchanged.
        with st.container(border=True, key=f"approval_{action.id}"):
            st.markdown(f"**Approve `{action.tool}`?**")
            st.text(action.preview)
            st.caption(f"Requested {action.created_at} - expires {action.expires_at}")
            left, right = st.columns(2)
            with left:
                if st.button(
                    "Approve", key=f"approve_{action.id}", type="primary", width="stretch"
                ):
                    outcome = service.execute(action.id)
                    if outcome.ok:
                        st.success(outcome.message)
                    else:
                        st.error(outcome.message)
                    st.rerun()
            with right:
                if st.button("Reject", key=f"reject_{action.id}", width="stretch"):
                    service.reject(action.id)
                    st.info("Rejected. Nothing was changed.")
                    st.rerun()


def _stream_reply(ctx: ui.AppContext, conversation_id: str, prompt: str) -> None:
    orchestrator = Orchestrator(
        llm=ctx.llm(),
        registry=ctx.build_registry(),
        repos=ctx.repos,
        settings=ctx.settings,
        conversation_id=conversation_id,
    )

    with st.chat_message("assistant", avatar=":material/smart_toy:"):
        placeholder = st.empty()
        status_placeholder = st.empty()
        text = ""
        notices: list[str] = []
        queued = 0
        failed: str | None = None

        try:
            for event in orchestrator.stream_turn(prompt):
                if isinstance(event, AssistantDelta):
                    text += event.text
                    placeholder.markdown(text + "▌")
                elif isinstance(event, ToolStatus):
                    status_placeholder.caption(event.text)
                elif isinstance(event, ApprovalQueued):
                    queued += 1
                elif isinstance(event, Notice):
                    notices.append(event.text)
                elif isinstance(event, TurnFailed):
                    failed = event.message
                elif isinstance(event, TurnFinished):
                    pass
        except LLMError as exc:
            failed = exc.message
        except Exception as exc:  # noqa: BLE001 - friendly wall, never a traceback
            failed = f"Something went wrong: {exc}"

        status_placeholder.empty()
        if text:
            placeholder.markdown(text)
        elif not failed:
            placeholder.caption("_No reply._")

        if failed:
            # Do not rerun on failure: the error must stay visible.
            st.error(failed)
            return

        flash: list[str] = list(notices)
        if queued:
            flash.append(
                f"{queued} action(s) need your approval. They have NOT run yet "
                "(see the cards below or the Approvals page)."
            )
        if flash:
            st.session_state["hashbot_flash"] = flash

    if text:
        try:
            with st.spinner("Tidying old context..."):
                orchestrator.maybe_update_summary()
        except Exception:  # noqa: BLE001 - purely optional
            pass
    st.rerun()


conversation_id = _ensure_conversation(ctx)
_sidebar(ctx, conversation_id)

caption = (
    "Ask HASHBOT about your tasks, calendar, inbox or notes. Connect your own Google "
    "account in Settings to switch on Tasks, Calendar and Email tools."
)
st.title("Chat")
st.caption(caption)
ui.mark_chat_page()
credential = ctx.credential_info()
if not credential["configured"]:
    ui.llm_missing_banner(ctx)
    st.stop()
if credential["fallback_note"]:
    st.info(credential["fallback_note"])

for message in st.session_state.pop("hashbot_flash", []):
    st.info(message)

ui.google_banner(ctx)
# Decorative only: the stylesheet hides this as soon as a message exists.
ui.welcome_block()
_render_history(ctx, conversation_id)
_render_approvals(ctx, conversation_id)

prompt = st.chat_input("Message HASHBOT...")
if prompt:
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(prompt)
    try:
        _stream_reply(ctx, conversation_id, prompt)
    except LLMError as exc:
        st.error(exc.message)
