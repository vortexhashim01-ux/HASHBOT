"""My API Configuration: each signed-in account manages its own AI provider keys.

Keys are personal. They are encrypted at rest (Fernet), never sent to another
account, never returned to the browser in full, and never written to the
activity log, a URL or browser storage. This page only ever shows a last-four
hint, the connection status and the last test message for the signed-in user's
own keys.

Google Gemini is the primary provider and the only one most people need.
Anthropic Claude lives in a collapsed "Optional AI Provider" section and is
never required for sign-up, sign-in or normal use.
"""

from __future__ import annotations

import html

import streamlit as st

import hashbot.ui as ui
from hashbot.apis.providers import get_provider
from hashbot.apis.vault import ApiKeyError
from hashbot.core.timeutil import human_dt, parse_iso

ctx = ui.page("My API Configuration", ":material/key:", page_key="api-keys")
user = ctx.user
assert user is not None
service = ctx.api_keys

# Clear inputs requested by the previous action BEFORE the widgets are created.
# Rotating the widget key forces a fresh, empty field: merely deleting the
# session-state entry leaves the browser's old typed value in place, which
# would keep the full secret visible in the input after Save / Test.
for stale_key in st.session_state.pop("api_clear_inputs", []):
    st.session_state[f"key_input_gen_{stale_key}"] = (
        int(st.session_state.get(f"key_input_gen_{stale_key}", 0)) + 1
    )
    st.session_state.pop(f"key_input_{stale_key}", None)
    st.session_state.pop(f"show_key_{stale_key}", None)

ui.narrow_page()

st.title("My API Configuration")
st.caption(
    "Connect your own AI provider key. HASHBOT uses it only for your account: chat and "
    "automatic email replies (including the background reply checker). The key is stored "
    "encrypted, never shown in full again, and never shared with another account."
)

flash = st.session_state.pop("api_config_flash", None)
if flash:
    kind, message = flash
    (st.success if kind == "success" else st.error)(message)

credential = ctx.credential_info()
with st.container(key="hb_api_effective"):
    if credential["configured"]:
        st.markdown(
            '<div class="hb-effective">'
            '<span class="hb-effective-label">ACTIVE FOR YOUR ACCOUNT</span>'
            f'<span class="hb-effective-value">{html.escape(credential["provider_name"])}'
            f' <code>{html.escape(str(credential["model"]))}</code></span>'
            f'<span class="hb-mono">via {html.escape(credential["key_source_label"])}</span>'
            + (
                f'<p class="hb-effective-detail">{html.escape(credential["fallback_note"])}</p>'
                if credential["fallback_note"]
                else ""
            )
            + "</div>",
            unsafe_allow_html=True,
        )
        if credential["source"] == "app":
            st.caption(
                "Administrator note: you have not saved a personal key for the selected "
                "provider, so the app-level `.env` key is being used. Save your own key "
                "below to take priority over `.env`."
            )
    else:
        st.warning(
            "**No usable AI key for your account yet.** "
            + (credential["error"] or ctx.missing_llm_message())
        )
        st.caption(
            f"The selected provider is {credential['selected_provider_name']}. Follow the "
            "steps below to create a key, then paste it into the card and save it."
        )

_STATUS_KIND = {
    "connected": "ok",
    "failed": "err",
    "untested": "warn",
    "none": "muted",
}


def _status_html(status) -> str:  # noqa: ANN001 - CredentialStatus
    if not status.configured:
        return ui.status_html("Not configured", "muted")
    return ui.status_html(
        f"{status.label} · saved key ••••{status.hint}",
        _STATUS_KIND.get(status.status, "muted"),
    )


def _provider_block(provider_key: str, *, primary: bool = False) -> None:
    info = get_provider(provider_key)
    status = service.status(user.id, provider_key)
    generation = int(st.session_state.get(f"key_input_gen_{provider_key}", 0))
    input_key = (
        f"key_input_{provider_key}" if generation == 0 else f"key_input_{provider_key}_{generation}"
    )

    with st.container(border=True, key=f"hb_provider_{provider_key}"):
        tag = '<span class="hb-tag">Primary</span>' if primary else ""
        st.markdown(
            '<div class="hb-provider-head">'
            f'<span class="hb-provider-logo" style="--hb-provider-accent:{info.accent}">'
            f"{info.logo_svg}</span>"
            '<span class="hb-provider-title">'
            f'<span class="hb-provider-name-row"><strong>{html.escape(info.name)}</strong>'
            f"{tag}</span>"
            f'<span class="hb-provider-meta">{html.escape(info.tagline)}</span>'
            "</span>"
            f'<span class="hb-provider-status">{_status_html(status)}</span>'
            "</div>"
            f'<p class="hb-provider-desc">{html.escape(info.description)}</p>',
            unsafe_allow_html=True,
        )

        if status.configured and status.last_tested_at:
            tested_at = human_dt(parse_iso(status.last_tested_at), ctx.settings.tz)
            st.caption(f"Last tested {tested_at}")
            if status.last_test_message:
                (st.success if status.last_test_ok else st.error)(status.last_test_message)
        elif status.configured:
            st.caption("Saved but not tested yet. Select **Test Connection** to check it.")

        entered = st.text_input(
            f"{info.name} API key",
            type="password",
            placeholder=info.placeholder,
            key=input_key,
            help=(
                f"{info.key_hint} Use the eye icon in the field to show or hide what you "
                "type. After saving, the full value is never shown again; only the last "
                "four characters are kept as a hint."
            ),
        )

        col_save, col_test, col_get = st.columns(3, gap="small")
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
        with col_get:
            ui.get_api_key_link(
                provider_key, label="Get API Key", key=f"get_key_{provider_key}"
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
                    "Select Test Connection to check it.",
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
                            " Tested the key you typed. It was NOT saved; select Save key to "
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

        st.caption(
            f"Get API Key opens {info.console_label} in a new tab. Only open key pages from "
            f"that button or type the official address ({info.console_url}). Never share a "
            "key in chat, email or a screenshot."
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
            # Keyed so the section stays open when the confirmation checkbox reruns.
            with st.expander("Remove saved key", key=f"remove_key_panel_{provider_key}"):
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


_provider_block("gemini", primary=True)

with st.expander("Optional AI Provider", expanded=False, key="hb_optional_provider"):
    st.caption(
        "Claude is optional and not required for sign-up, sign-in or normal use. Add an "
        "Anthropic key only if you prefer Claude models or want a second provider."
    )
    _provider_block("anthropic")

with st.expander("How your key is protected"):
    st.markdown(
        "- Encrypted at rest with Fernet using `HASHBOT_TOKEN_ENCRYPTION_KEY`. The database "
        "never stores the plain key.\n"
        "- The full key is never sent back to this page after saving - only the last four "
        "characters are shown to you as a hint.\n"
        "- Never shown to the administrator, never written to the activity log, never put "
        "in a URL or browser storage.\n"
        "- Used only for your own requests. If your key is missing, HASHBOT stops and tells "
        "you what to do; it never borrows another account's key."
    )
