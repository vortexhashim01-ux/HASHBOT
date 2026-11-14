"""HASHBOT chat page (Streamlit entry point).

Run with:  streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.config.settings import get_settings
from hashbot.core.approvals import ApprovalService
from hashbot.core.events import (
    ApprovalQueued,
    AssistantDelta,
    Notice,
    ToolStatus,
    TurnFailed,
    TurnFinished,
)
from hashbot.core.history import text_of
from hashbot.core.orchestrator import Orchestrator
from hashbot.llm.client import LLMError

ui.setup_page("Chat")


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
    settings = ctx.settings
    with st.sidebar:
        ui.sidebar_brand()

        if not ctx.has_llm_key():
            st.error("No API key: chat is disabled.")

        if st.button("New chat", width="stretch", type="primary"):
            conversation = ctx.repos.conversations.create()
            st.session_state["conversation_id"] = conversation.id
            st.rerun()

        st.markdown("#### Conversations")
        conversations = ctx.repos.conversations.list_all()
        for conversation in conversations:
            label = conversation.title or "Untitled chat"
            if len(label) > 34:
                label = label[:31] + "..."
            if st.button(
                label,
                key=f"conv_select_{conversation.id}",
                width="stretch",
                type="primary" if conversation.id == conversation_id else "secondary",
            ):
                st.session_state["conversation_id"] = conversation.id
                st.rerun()

        st.divider()
        with st.expander("Manage this chat"):
            current = ctx.repos.conversations.get(conversation_id)
            new_title = st.text_input(
                "Title", value=(current.title if current else ""), key="rename_title"
            )
            if st.button("Rename", width="stretch"):
                ctx.repos.conversations.rename(conversation_id, new_title)
                st.rerun()

            confirm = st.checkbox("I want to delete this chat", key="confirm_delete")
            if st.button(
                "Delete chat",
                width="stretch",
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
        st.caption(f"Model: {settings.llm_model} ({settings.llm_provider})")
        st.caption(f"Timezone: {settings.tz}")
        if st.button("Reload .env", width="stretch"):
            ui.reload_settings()
            st.rerun()


def _render_history(ctx: ui.AppContext, conversation_id: str) -> None:
    for row in ctx.repos.messages.list_for(conversation_id):
        if row.role == "assistant":
            body = text_of(row)
            if not body:
                continue
            with st.chat_message("assistant"):
                st.markdown(body)
                tool_names = [
                    block.get("name", "")
                    for block in (row.blocks or [])
                    if block.get("type") == "tool_use"
                ]
                if tool_names:
                    st.caption("Used: " + ", ".join(name for name in tool_names if name))
        else:
            # Tool results are plumbing; only show real user messages.
            if row.blocks and any(block.get("type") == "tool_result" for block in row.blocks):
                continue
            if not row.content.strip():
                continue
            with st.chat_message("user"):
                st.markdown(row.content)


def _render_approvals(ctx: ui.AppContext, conversation_id: str) -> None:
    ctx.repos.pending.expire_due()
    actions = ctx.repos.pending.list(statuses=["pending"], conversation_id=conversation_id)
    if not actions:
        return

    st.markdown("### Waiting for your approval")
    st.caption("Nothing below has run yet. Approving is the only way it can run.")
    service = ApprovalService(ctx.repos, ctx.build_registry(), ctx.settings)

    for action in actions:
        with st.container(border=True):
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

    with st.chat_message("assistant"):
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
                    placeholder.markdown(text + "â–Œ")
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


def main() -> None:
    settings = get_settings()
    if not ui.guard_password(settings):
        return

    ctx = ui.context()
    conversation_id = _ensure_conversation(ctx)
    _sidebar(ctx, conversation_id)

    caption = (
        "Chat with your assistant. Tasks, calendar and email tools switch on automatically "
        "when Google is configured."
    )
    if ctx.repos.messages.list_for(conversation_id):
        st.title("HASHBOT")
        st.caption(caption)
    else:
        ui.hero(caption)
    if not ctx.has_llm_key():
        ui.llm_missing_banner(settings.llm_provider)
        return

    for message in st.session_state.pop("hashbot_flash", []):
        st.info(message)

    ui.google_banner(ctx)
    _render_history(ctx, conversation_id)
    _render_approvals(ctx, conversation_id)

    prompt = st.chat_input("Message HASHBOT...")
    if prompt:
        with st.chat_message("user"):
            st.markdown(prompt)
        try:
            _stream_reply(ctx, conversation_id, prompt)
        except LLMError as exc:
            st.error(exc.message)


main()
