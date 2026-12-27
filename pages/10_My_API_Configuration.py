"""My API Configuration: each signed-in account manages its own AI provider keys.

Keys are personal. They are encrypted at rest (Fernet), never sent to another
account, never returned to the browser in full, and never written to the
activity log, a URL or browser storage. This page only ever shows a last-four
hint, the connection status and the last test message for the signed-in user's
own keys.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.apis.providers import PROVIDER_ORDER, get_provider
from hashbot.apis.vault import ApiKeyError
from hashbot.core.timeutil import human_dt, parse_iso

ctx = ui.page("My API Configuration", "🔑", page_key="api-keys")
user = ctx.user
assert user is not None
service = ctx.api_keys

# Clear inputs requested by the previous action BEFORE the widgets are created.
for stale_key in st.session_state.pop("api_clear_inputs", []):
    st.session_state.pop(f"key_input_{stale_key}", None)
    st.session_state.pop(f"show_key_{stale_key}", None)

st.title("🔑 My API Configuration")
st.caption(
    "Connect your own AI provider key. Your key is stored encrypted for your account only, "
    "is never shown in full again, and is never used for anyone else or taken from another "
    "account. HASHBOT uses it for your chat, email replies, briefing wording and other "
    "automations."
)

flash = st.session_state.pop("api_config_flash", None)
if flash:
    kind, message = flash
    (st.success if kind == "success" else st.error)(message)

credential = ctx.credential_info()
if credential["configured"]:
    with st.container(border=True, key="hb_api_effective"):
        st.markdown(
            f"**Active for your account:** {credential['provider_name']} "
            f"(`{credential['model']}`) using **{credential['key_source_label']}**."
        )
        if credential["fallback_note"]:
            st.info(credential["fallback_note"])
        if credential["source"] == "app":
            st.caption(
                "Administrator note: you have not saved a personal key for the selected "
                "provider, so the app-level `.env` key is being used. Save your own key below "
                "to take priority over `.env`."
            )
else:
    st.warning(
        "**No usable AI key for your account yet.** "
        + (credential["error"] or ctx.missing_llm_message())
    )
    st.caption(
        "The selected provider is "
        f"{credential['selected_provider_name']}. Follow the guide below to create a key, "
        "then paste it into the matching card."
    )

st.divider()

PRIMARY = {"connected": "🟢", "failed": "🔴", "untested": "🟡", "none": "⚪"}


def _status_line(status) -> str:  # noqa: ANN001 - CredentialStatus
    icon = PRIMARY.get(status.status, "⚪")
    if not status.configured:
        return "⚪ Not configured yet"
    return f"{icon} {status.label} · saved key ••••{status.hint}"


for provider_key in PROVIDER_ORDER:
    info = get_provider(provider_key)
    status = service.status(user.id, provider_key)
    input_key = f"key_input_{provider_key}"
    show_key = f"show_key_{provider_key}"

    with st.container(border=True, key=f"hb_provider_{provider_key}"):
        st.markdown(
            f'<div class="hb-provider-head">'
            f'<span class="hb-provider-logo" style="--hb-provider-accent:{info.accent}">'
            f"{info.logo_svg}</span>"
            f'<span class="hb-provider-title"><strong>{info.name}</strong>'
            f'<span class="hb-provider-tag">{info.tagline}</span></span>'
            f"</div>",
            unsafe_allow_html=True,
        )
        st.caption(info.description)

        st.markdown(f"**Status:** {_status_line(status)}")
        if status.configured and status.last_tested_at:
            tested_at = human_dt(parse_iso(status.last_tested_at), ctx.settings.tz)
            st.caption(f"Last tested: {tested_at}")
            if status.last_test_message:
                (st.success if status.last_test_ok else st.error)(status.last_test_message)
        elif status.configured:
            st.caption("Saved but not tested yet. Click **Test Connection** to check it.")

        left, right = st.columns([3, 1])
        with right:
            show = st.toggle("Show key while typing", key=show_key)
        with left:
            entered = st.text_input(
                f"{info.name} API key",
                type="default" if show else "password",
                placeholder=info.placeholder,
                key=input_key,
                help=(
                    f"{info.key_hint} The full value is never shown again after saving; "
                    "only the last four characters are kept as a hint."
                ),
            )

        col_save, col_test = st.columns(2)
        with col_save:
            save_clicked = st.button(
                "Save key",
                key=f"save_key_{provider_key}",
                type="primary",
                width="stretch",
            )
        with col_test:
            test_clicked = st.button(
                "Test Connection",
                key=f"test_key_{provider_key}",
                width="stretch",
                help=(
                    "Sends one tiny real request. If you typed a new key it tests what you "
                    "typed without saving it; otherwise it tests your saved key."
                ),
            )

        if save_clicked:
            try:
                saved = service.save_key(user, provider_key, entered or "")
            except ApiKeyError as exc:
                st.session_state["api_config_flash"] = ("error", exc.message)
            else:
                st.session_state["api_config_flash"] = (
                    "success",
                    f"Saved your {info.name} key (ends with ••••{saved.hint}). "
                    "It is encrypted at rest; the full key is not shown again. "
                    "Click Test Connection to check it.",
                )
                st.session_state["api_clear_inputs"] = [provider_key]
            st.rerun()

        if test_clicked:
            typed = (entered or "").strip()
            try:
                with st.spinner(f"Testing your {info.short_name} key..."):
                    if typed:
                        result = service.test_entered_key(user, provider_key, typed)
                        source_note = (
                            " Tested the key you typed. It was NOT saved; click Save key to "
                            "keep it."
                            if result.ok
                            else " The key you typed was NOT saved."
                        )
                    elif status.configured:
                        result = service.test_saved_key(user, provider_key)
                        source_note = " Tested your saved key."
                    else:
                        st.session_state["api_config_flash"] = (
                            "error",
                            f"Paste your {info.name} API key first, or save one and test it.",
                        )
                        st.rerun()
            except ApiKeyError as exc:
                st.session_state["api_config_flash"] = ("error", exc.message)
            else:
                elapsed = f" ({result.latency_ms} ms)" if result.latency_ms else ""
                st.session_state["api_config_flash"] = (
                    "success" if result.ok else "error",
                    f"{result.message}{elapsed}{source_note}",
                )
                st.session_state["api_clear_inputs"] = [provider_key]
            st.rerun()

        st.markdown(
            f'<a class="hb-key-get" href="{info.console_url}" target="_blank" '
            f'rel="noopener noreferrer">Get API Key ↗'
            f'<span class="hb-key-get-sub"> · opens {info.console_label} in a new tab</span></a>',
            unsafe_allow_html=True,
        )
        st.caption(
            f"Only open key pages from the button above or type the official address "
            f"({info.console_url}). Never share a key in chat, email or a screenshot."
        )

        with st.expander(f"Step-by-step: how to get your {info.short_name} key"):
            for number, step in enumerate(info.guide_steps, start=1):
                st.markdown(f"{number}. {step}")
            if info.tips:
                st.markdown("**Good to know**")
                for tip in info.tips:
                    st.markdown(f"- {tip}")
            st.caption(f"Official docs: {info.docs_url}")

        if status.configured:
            with st.expander("Remove saved key"):
                st.caption(
                    f"This deletes your saved {info.name} key from HASHBOT. It does not "
                    "revoke the key at the provider - do that in the provider console too "
                    "if the key may have leaked."
                )
                confirm_remove = st.checkbox(
                    f"I want to remove my saved {info.name} key",
                    key=f"confirm_remove_key_{provider_key}",
                )
                if st.button(
                    "Remove saved key",
                    key=f"remove_key_{provider_key}",
                    disabled=not confirm_remove,
                ):
                    removed = service.remove_key(user, provider_key)
                    st.session_state["api_config_flash"] = (
                        "success",
                        f"Removed your saved {info.name} key."
                        if removed
                        else f"No saved {info.name} key was found.",
                    )
                    st.rerun()

st.divider()
st.info(
    "**How your key is protected**\n\n"
    "- Encrypted at rest with Fernet using `HASHBOT_TOKEN_ENCRYPTION_KEY`. The database "
    "never stores the plain key.\n"
    "- The full key is never sent back to this page after saving - only the last four "
    "characters are shown to you as a hint.\n"
    "- Never shown to the administrator, never written to the activity log, never put in a "
    "URL or browser storage.\n"
    "- Used only for your own requests. If your key is missing, HASHBOT stops and tells you "
    "what to do; it never borrows another account's key."
)
