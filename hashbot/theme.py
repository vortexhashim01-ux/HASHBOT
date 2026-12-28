"""Shared visual theme for every HASHBOT page.

The theme is split in two halves:

* ``.streamlit/config.toml`` sets the dark palette, font size and corner radii
  that Streamlit can apply natively (including the dataframe grid).
* This module adds what config cannot express: the graphite surface system,
  type hierarchy, sidebar, inputs, buttons, tables, auth layout, provider
  configuration blocks and the empty-chat state.

Design direction: a night-shift operations console. Graphite surfaces, hairlines,
one periwinkle signal accent, off-white text, monospace status readouts. No hue
gradients, glows, blur glass, floating orbs or looping animation.

Safety rules followed here:

* ``_CSS`` and the welcome markup are constant strings. No LLM output, e-mail
  text, sheet value, or user input is ever formatted into them, so
  ``unsafe_allow_html`` only ever receives markup this file wrote.
* Selectors use stable ``data-testid`` values, ``aria-`` states, or classes we
  create ourselves (``st-key-...`` and ``hb-...``). Emotion's
  ``st-emotion-cache-*`` names are never referenced because they change with
  every Streamlit release.
* Every block stands alone. If a test id is renamed in a future Streamlit, only
  that block stops applying and the app keeps working with its default look.
"""

from __future__ import annotations

import streamlit as st

_CSS = """
/* ===========================================================================
   1. Design tokens
   ---------------------------------------------------------------------------
   One graphite ramp, one signal accent, three text roles. Semantic colours are
   used only for state (ok / warning / danger), never as decoration.
   =========================================================================== */
:root {
  /* Surfaces: deepest -> raised */
  --hb-bg: #0b0c0f;
  --hb-bg-elevated: #0f1014;
  --hb-surface: #13151a;
  --hb-surface-2: #191c22;
  --hb-surface-3: #21252d;
  --hb-field: #0f1116;

  /* Hairlines */
  --hb-line: rgba(255, 255, 255, 0.08);
  --hb-line-strong: rgba(255, 255, 255, 0.14);
  --hb-line-subtle: rgba(255, 255, 255, 0.05);

  /* Text roles */
  --hb-text: #ededf0;
  --hb-text-2: #b8bcc6;
  --hb-muted: #8f96a3;

  /* Signal accent (also the Streamlit primary colour) */
  --hb-accent: #8fa8ff;
  --hb-accent-hover: #a3b7ff;
  --hb-accent-ink: #0b1020;
  --hb-tint: rgba(143, 168, 255, 0.12);
  --hb-tint-strong: rgba(143, 168, 255, 0.2);

  /* State */
  --hb-ok: #4cc38a;
  --hb-ok-text: #a9dcc4;
  --hb-ok-bg: rgba(76, 195, 138, 0.1);
  --hb-warn: #d8a84e;
  --hb-warn-text: #e7d0a2;
  --hb-warn-bg: rgba(216, 168, 78, 0.1);
  --hb-danger: #e57278;
  --hb-danger-text: #efb1b5;
  --hb-danger-bg: rgba(229, 114, 120, 0.1);

  /* Geometry */
  --hb-radius-xs: 4px;
  --hb-radius-sm: 8px;
  --hb-radius-md: 12px;
  --hb-radius-lg: 16px;

  /* Spacing scale (4px rhythm) */
  --hb-s1: 4px;
  --hb-s2: 8px;
  --hb-s3: 12px;
  --hb-s4: 16px;
  --hb-s5: 20px;
  --hb-s6: 24px;
  --hb-s7: 32px;

  /* Type */
  --hb-font: "Inter", "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, sans-serif;
  --hb-font-mono: ui-monospace, "Cascadia Mono", "Cascadia Code", "SFMono-Regular", Consolas, monospace;

  /* Motion */
  --hb-ease: cubic-bezier(0.22, 1, 0.36, 1);
  --hb-dur: 140ms;
}

/* ===========================================================================
   2. Base, app shell and typography
   =========================================================================== */
html {
  /* Match .streamlit/config.toml baseFontSize so 1rem is always 16px. Every
     size in this stylesheet is authored on a 16px scale (0.875rem = 14px,
     0.9375rem = 15px, 1.625rem = 26px). */
  font-size: 16px;
}

html,
body,
.stApp,
[data-testid="stAppViewContainer"] {
  font-family: var(--hb-font);
  -webkit-font-smoothing: antialiased;
}

[data-testid="stApp"] {
  background: var(--hb-bg);
  color: var(--hb-text);
}

[data-testid="stAppViewContainer"],
[data-testid="stMain"] {
  background: transparent;
}

[data-testid="stHeader"] {
  background: transparent;
}

/* Streamlit's rainbow top strip is decoration, not product chrome. */
[data-testid="stDecoration"] {
  display: none !important;
}

st-app,
button,
input,
textarea,
select {
  font-family: var(--hb-font);
}

/* Content column: fluid app proportions, capped on ultrawide screens. */
[data-testid="stMainBlockContainer"] {
  width: 100%;
  max-width: 1400px;
  margin: 0 auto;
  padding: 24px 32px 72px;
}

[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
  gap: 12px;
  width: 100%;
  min-width: 0;
}

[data-testid="stVerticalBlock"] {
  gap: 12px;
  min-width: 0;
}

[data-testid="stHorizontalBlock"] {
  gap: 12px;
}

[data-testid="stColumn"] {
  min-width: 0;
}

/* Page title */
[data-testid="stHeading"] h1 {
  margin: 0;
  padding: 0 0 4px;
  font-size: 1.75rem;
  line-height: 1.2;
  font-weight: 500;
  letter-spacing: -0.015em;
  color: var(--hb-text);
}

/* Section heading (st.subheader / st.header) */
[data-testid="stHeading"] h2,
[data-testid="stHeading"] h3 {
  margin: 0;
  padding: 8px 0 2px;
  font-size: 1.0625rem;
  line-height: 1.3;
  font-weight: 500;
  letter-spacing: -0.005em;
  color: var(--hb-text);
}

[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2 {
  font-weight: 500;
  letter-spacing: -0.01em;
}
[data-testid="stMarkdownContainer"] h3 {
  margin: 0.5rem 0 0.25rem;
  font-size: 1.0625rem;
  line-height: 1.3;
  font-weight: 500;
  letter-spacing: -0.005em;
}

[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li {
  font-size: 0.9375rem;
  line-height: 1.6;
}

[data-testid="stMarkdownContainer"] > p {
  margin-bottom: 0.5rem;
}
[data-testid="stMarkdownContainer"] > p:last-child {
  margin-bottom: 0;
}

[data-testid="stMarkdownContainer"] ul,
[data-testid="stMarkdownContainer"] ol {
  margin-bottom: 0.5rem;
  padding-left: 1.25rem;
}
[data-testid="stMarkdownContainer"] li {
  margin-bottom: 0.25rem;
}

[data-testid="stMarkdownContainer"] a {
  color: var(--hb-accent);
  text-decoration: none;
  text-underline-offset: 2px;
}
[data-testid="stMarkdownContainer"] a:hover {
  text-decoration: underline;
}

[data-testid="stMarkdownContainer"] strong {
  font-weight: 600;
  color: var(--hb-text);
}

/* Helper text: small, muted, readable. */
[data-testid="stCaptionContainer"] {
  color: var(--hb-muted);
  font-size: 0.8125rem;
  line-height: 1.5;
}

/* Streamlit offsets markdown/caption blocks with a compensating negative
   bottom margin for its default paragraph spacing. Our type scale sets those
   margins explicitly, so the negative offset only shortens each block by 1rem
   and lets custom HTML (account panel, stat strips, auth divider, provider
   headers) visually overlap the next element. Reset it once, here. */
[data-testid="stMarkdownContainer"],
[data-testid="stCaptionContainer"] {
  margin-bottom: 0 !important;
}
[data-testid="stCaptionContainer"] p {
  font-size: inherit;
  line-height: inherit;
  margin: 0;
}
[data-testid="stCaptionContainer"] strong {
  color: var(--hb-text-2);
  font-weight: 500;
}

[data-testid="stMarkdownContainer"] code,
[data-testid="stCode"] code {
  font-family: var(--hb-font-mono);
  font-size: 0.85em;
  overflow-wrap: anywhere;
}
[data-testid="stMarkdownContainer"] :not(pre) > code {
  padding: 1px 5px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-xs);
  background: var(--hb-field);
  color: var(--hb-text-2);
}

[data-testid="stCode"],
[data-testid="stMarkdownPre"] {
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-sm);
  background: var(--hb-field);
}
[data-testid="stCode"] pre,
[data-testid="stMarkdownPre"] pre {
  overflow-x: auto;
}

/* Hairline dividers */
hr {
  margin: 8px 0;
  border: 0;
  border-top: 1px solid var(--hb-line);
}

/* Brand lockup (sidebar + collapsed rail): keep the supplied artwork exactly
   as designed - gradient mark and wordmark - and always preserve its ratio. */
img[data-testid="stSidebarLogo"],
img[data-testid="stHeaderLogo"],
[data-testid="stSidebarLogo"] img,
[data-testid="stHeaderLogo"] img {
  width: auto;
  max-width: 100%;
  height: 32px;
  max-height: 32px;
  object-fit: contain;
  filter: none;
}

/* Hover toolbars on images/cards add noise; keep the content, drop the chrome. */
.st-key-hb_auth_card [data-testid="stElementToolbar"] {
  display: none !important;
}

/* ===========================================================================
   3. Sidebar
   =========================================================================== */
[data-testid="stSidebar"] {
  background: var(--hb-bg-elevated);
  border-right: 1px solid var(--hb-line);
}

[data-testid="stSidebarHeader"] {
  height: auto;
  padding: 14px 10px 6px 8px;
}

[data-testid="stSidebarNav"] {
  padding: 4px 8px 8px;
}

[data-testid="stSidebarNav"] > ul {
  gap: 2px;
}

[data-testid="stSidebarNavLink"] {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 34px;
  margin: 0;
  padding: 6px 10px;
  border-radius: var(--hb-radius-sm);
  color: var(--hb-text-2);
  font-size: 0.875rem;
  font-weight: 400;
  line-height: 1.2;
  text-decoration: none;
  transition: background-color var(--hb-dur) var(--hb-ease),
    color var(--hb-dur) var(--hb-ease);
}

[data-testid="stSidebarNavLink"] span {
  color: inherit;
}

[data-testid="stSidebarNavLink"] [data-testid="stIconMaterial"] {
  width: 18px;
  font-size: 18px;
  line-height: 1;
  color: inherit;
  opacity: 0.8;
}

[data-testid="stSidebarNavLink"]:hover {
  background: rgba(255, 255, 255, 0.05);
  color: var(--hb-text);
}

[data-testid="stSidebarNavLink"][aria-current="page"] {
  background: var(--hb-surface-2);
  color: var(--hb-text);
  font-weight: 500;
  box-shadow: inset 2px 0 0 var(--hb-accent);
}

[data-testid="stSidebarNavLink"][aria-current="page"] [data-testid="stIconMaterial"] {
  opacity: 1;
  color: var(--hb-accent);
}

[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
  font-size: 0.75rem;
  line-height: 1.45;
}

/* Brand caption: quiet, sits close under the wordmark. */
.st-key-hb_brand {
  margin: 0 16px;
  padding-top: 2px;
}
.st-key-hb_brand [data-testid="stCaptionContainer"] {
  font-size: 0.75rem;
  color: var(--hb-muted);
}

/* Account panel at the bottom of the sidebar content. */
.st-key-hb_sidebar_account {
  margin: 4px 12px 14px;
  padding: 14px 2px 0;
  border-top: 1px solid var(--hb-line);
  gap: 8px;
}

.hb-account {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.hb-account-name {
  font-size: 0.875rem;
  font-weight: 500;
  line-height: 1.3;
  color: var(--hb-text);
  overflow-wrap: anywhere;
}
.hb-account-email {
  font-size: 0.8125rem;
  line-height: 1.35;
  color: var(--hb-muted);
  overflow-wrap: anywhere;
}
.hb-account-row {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: 2px;
  font-family: var(--hb-font-mono);
  font-size: 0.75rem;
  line-height: 1.4;
  color: var(--hb-text-2);
  overflow-wrap: anywhere;
}
.hb-account-row .hb-dot {
  flex: 0 0 6px;
  width: 6px;
  height: 6px;
}

.st-key-hb_sidebar_account [data-testid="stBaseButton-secondary"] {
  min-height: 34px;
  padding: 4px 10px;
  font-size: 0.8125rem;
}

/* Conversation list in the chat sidebar */
.st-key-hb_conv_list {
  max-height: 34vh;
  overflow-y: auto;
  padding-right: 2px;
  overscroll-behavior: contain;
  gap: 2px;
}

.st-key-hb_conv_list [data-testid="stBaseButton-secondary"],
.st-key-hb_conv_list [data-testid="stBaseButton-primary"] {
  justify-content: flex-start;
  min-height: 34px;
  padding: 5px 10px;
  border: 1px solid transparent;
  border-radius: var(--hb-radius-sm);
  background: transparent;
  box-shadow: none;
  color: var(--hb-text-2);
  font-weight: 400;
  text-align: left;
}

.st-key-hb_conv_list [data-testid="stBaseButton-secondary"]:hover {
  background: rgba(255, 255, 255, 0.05);
  border-color: transparent;
  color: var(--hb-text);
}

.st-key-hb_conv_list [data-testid="stBaseButton-primary"] {
  background: var(--hb-surface-2);
  border-color: transparent;
  box-shadow: inset 2px 0 0 var(--hb-accent);
  color: var(--hb-text);
  font-weight: 500;
}
.st-key-hb_conv_list [data-testid="stBaseButton-primary"]:hover {
  background: var(--hb-surface-3);
}

.st-key-hb_conv_list button > div {
  flex: 1 1 auto;
  min-width: 0;
  justify-content: flex-start;
  text-align: left;
}
.st-key-hb_conv_list button p {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: left;
}

/* ===========================================================================
   4. Buttons
   =========================================================================== */
[data-testid="stButton"] button,
[data-testid="stPopoverButton"],
[data-testid="stDownloadButton"] button,
[data-testid="stFormSubmitButton"] button,
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-secondary"],
[data-testid="stBaseButton-primaryFormSubmit"],
[data-testid="stBaseButton-secondaryFormSubmit"] {
  min-height: 38px;
  padding: 6px 14px;
  border-radius: var(--hb-radius-sm);
  font-family: var(--hb-font);
  font-size: 0.875rem;
  font-weight: 500;
  line-height: 1.25;
  box-shadow: none;
  transition: background-color var(--hb-dur) var(--hb-ease),
    border-color var(--hb-dur) var(--hb-ease),
    color var(--hb-dur) var(--hb-ease),
    opacity var(--hb-dur) var(--hb-ease);
}

[data-testid="stButton"] button p,
[data-testid="stPopoverButton"] p,
[data-testid="stDownloadButton"] button p,
[data-testid="stFormSubmitButton"] button p,
[data-testid="stBaseButton-primary"] p,
[data-testid="stBaseButton-secondary"] p,
[data-testid="stBaseButton-primaryFormSubmit"] p,
[data-testid="stBaseButton-secondaryFormSubmit"] p {
  font-size: inherit !important;
  font-weight: inherit;
  line-height: inherit;
  color: inherit !important;
}

/* Primary: the one accent action on a screen. */
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-primaryFormSubmit"],
[data-testid="stButton"] button[kind="primary"],
[data-testid="stButton"] button[kind="primaryFormSubmit"],
[data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"] {
  background: var(--hb-accent);
  border: 1px solid var(--hb-accent);
  color: var(--hb-accent-ink);
  font-weight: 600;
}
[data-testid="stBaseButton-primary"]:hover,
[data-testid="stBaseButton-primaryFormSubmit"]:hover,
[data-testid="stButton"] button[kind="primary"]:hover,
[data-testid="stButton"] button[kind="primaryFormSubmit"]:hover,
[data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"]:hover {
  background: var(--hb-accent-hover);
  border-color: var(--hb-accent-hover);
  color: var(--hb-accent-ink);
}

/* Secondary: quiet raised surface, never competes with the primary action. */
[data-testid="stBaseButton-secondary"],
[data-testid="stBaseButton-secondaryFormSubmit"],
[data-testid="stButton"] button[kind="secondary"],
[data-testid="stButton"] button[kind="secondaryFormSubmit"],
[data-testid="stPopoverButton"],
[data-testid="stDownloadButton"] button {
  background: var(--hb-surface-2);
  border: 1px solid var(--hb-line-strong);
  color: var(--hb-text);
}
[data-testid="stBaseButton-secondary"]:hover,
[data-testid="stBaseButton-secondaryFormSubmit"]:hover,
[data-testid="stButton"] button[kind="secondary"]:hover,
[data-testid="stButton"] button[kind="secondaryFormSubmit"]:hover,
[data-testid="stPopoverButton"]:hover,
[data-testid="stDownloadButton"] button:hover {
  background: var(--hb-surface-3);
  border-color: rgba(255, 255, 255, 0.2);
  color: var(--hb-text);
}

/* Disabled means "not available yet": fade, do not recolour. */
[data-testid="stBaseButton-primary"]:disabled,
[data-testid="stBaseButton-secondary"]:disabled,
[data-testid="stBaseButton-primaryFormSubmit"]:disabled,
[data-testid="stBaseButton-secondaryFormSubmit"]:disabled,
[data-testid="stButton"] button:disabled {
  opacity: 0.42;
  filter: none;
  cursor: not-allowed;
}

[data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {
  min-height: 38px;
  border-radius: var(--hb-radius-sm);
  box-shadow: none;
}

/* External link buttons match secondary buttons, including the icon gap. */
[data-testid="stLinkButton"] a {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 38px;
  padding: 6px 14px;
  border: 1px solid var(--hb-line-strong);
  border-radius: var(--hb-radius-sm);
  background: var(--hb-surface-2);
  color: var(--hb-text) !important;
  font-family: var(--hb-font);
  font-size: 0.875rem;
  font-weight: 500;
  line-height: 1.25;
  text-decoration: none !important;
  box-shadow: none;
  transition: background-color var(--hb-dur) var(--hb-ease),
    border-color var(--hb-dur) var(--hb-ease),
    color var(--hb-dur) var(--hb-ease);
}
[data-testid="stLinkButton"] a:hover {
  background: var(--hb-surface-3);
  border-color: rgba(255, 255, 255, 0.2);
  color: var(--hb-text) !important;
}
[data-testid="stLinkButton"] a p {
  font-size: inherit !important;
  font-weight: inherit;
  line-height: inherit;
  color: inherit !important;
}
[data-testid="stLinkButton"] [data-testid="stIconMaterial"] {
  font-size: 17px;
  line-height: 1;
}

/* Destructive buttons: neutral until hovered, then a quiet danger outline. */
[class*="st-key-delete_user_button_"] button:not(:disabled),
[class*="st-key-remove_key_"] button:not(:disabled) {
  border-color: rgba(229, 114, 120, 0.35);
  color: var(--hb-danger-text);
}
[class*="st-key-delete_user_button_"] button:not(:disabled):hover,
[class*="st-key-remove_key_"] button:not(:disabled):hover {
  border-color: rgba(229, 114, 120, 0.6);
  background: var(--hb-danger-bg);
  color: #f7cdd0;
}

/* Keyboard focus is always visible and inside the palette. */
button:focus-visible,
a:focus-visible,
[role="tab"]:focus-visible,
[data-testid="stSidebarNavLink"]:focus-visible,
[data-testid^="stBaseButton"]:focus-visible {
  outline: 2px solid var(--hb-accent) !important;
  outline-offset: 2px;
}

/* ===========================================================================
   5. Inputs and form controls
   =========================================================================== */
[data-testid="stWidgetLabel"] p {
  font-size: 0.875rem;
  font-weight: 500;
  line-height: 1.35;
  color: var(--hb-text);
}

[data-testid="stTooltipIcon"] button {
  color: var(--hb-muted);
}

/* Text, password and number fields share one control geometry: 44px tall,
   8px radius, graphite field, accent focus ring. */
[data-testid="stTextInputRootElement"],
[data-testid="stNumberInputContainer"],
[data-testid="stTextArea"] textarea,
[data-testid="stDateInput"] > div > div {
  min-height: 44px;
  border: 1px solid var(--hb-line-strong);
  border-radius: var(--hb-radius-sm);
  background: var(--hb-field);
  box-shadow: none;
  transition: border-color var(--hb-dur) var(--hb-ease),
    box-shadow var(--hb-dur) var(--hb-ease);
}

[data-testid="stTextInputRootElement"]:focus-within,
[data-testid="stNumberInputContainer"]:focus-within,
[data-testid="stTextArea"] textarea:focus,
[data-testid="stDateInput"] > div > div:focus-within {
  border-color: var(--hb-accent);
  box-shadow: 0 0 0 3px var(--hb-tint);
  background: var(--hb-field);
}

[data-testid="stTextInputField"],
[data-testid="stNumberInputField"] {
  height: 42px;
  padding: 9px 12px;
  border: 0;
  border-radius: var(--hb-radius-sm);
  background: transparent;
  color: var(--hb-text);
  font-size: 0.9375rem;
  line-height: 1.4;
  box-shadow: none;
}

[data-testid="stTextInputField"]:focus-visible,
[data-testid="stNumberInputField"]:focus-visible {
  outline: none !important;
}

[data-testid="stTextInputField"]::placeholder,
[data-testid="stNumberInputField"]::placeholder,
[data-testid="stChatInputTextArea"]::placeholder,
textarea::placeholder {
  color: #6f7580;
  opacity: 1;
}

/* Password visibility control: one centered 36px target inside the field. */
[data-testid="stTextInputRootElement"] > div:has(> button[aria-label]) {
  display: flex;
  flex: 0 0 40px;
  align-items: center;
  justify-content: center;
  align-self: stretch;
  padding-right: 4px;
}
[data-testid="stTextInputRootElement"] > div > button[aria-label] {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  min-height: 36px;
  padding: 0;
  border: 0;
  border-radius: var(--hb-radius-xs);
  background: transparent;
  color: var(--hb-muted);
  transition: background-color var(--hb-dur) var(--hb-ease),
    color var(--hb-dur) var(--hb-ease);
}
[data-testid="stTextInputRootElement"] > div > button[aria-label]:hover {
  background: var(--hb-surface-2);
  color: var(--hb-text);
}
[data-testid="stTextInputRootElement"] > div > button[aria-label] [data-testid="stIconMaterial"] {
  font-size: 19px;
  line-height: 1;
}

[data-testid="stNumberInputStepDown"],
[data-testid="stNumberInputStepUp"] {
  background: transparent;
  color: var(--hb-text-2);
}
[data-testid="stNumberInputStepDown"]:hover,
[data-testid="stNumberInputStepUp"]:hover {
  background: var(--hb-surface-2);
  color: var(--hb-text);
}

/* Select boxes (Streamlit 1.67 uses react-aria comboboxes). */
[data-testid="stSelectbox"] [role="group"],
[data-testid="stMultiSelect"] [role="group"],
[data-testid="stSelectbox"] [data-rac][role="group"] {
  min-height: 44px;
  border: 1px solid var(--hb-line-strong);
  border-radius: var(--hb-radius-sm);
  background: var(--hb-field);
  box-shadow: none;
  transition: border-color var(--hb-dur) var(--hb-ease),
    box-shadow var(--hb-dur) var(--hb-ease);
}
[data-testid="stSelectbox"] [role="group"]:focus-within,
[data-testid="stMultiSelect"] [role="group"]:focus-within {
  border-color: var(--hb-accent);
  box-shadow: 0 0 0 3px var(--hb-tint);
}
[data-testid="stSelectbox"] input[role="combobox"] {
  height: 42px;
  padding: 0 8px 0 12px;
  background: transparent;
  color: var(--hb-text);
  font-size: 0.9375rem;
}
[data-testid="stSelectbox"] button[aria-label="Open"],
[data-testid="stMultiSelect"] button[aria-label="Open"] {
  color: var(--hb-muted);
}

/* Checkboxes: readable labels, accent fill when checked. */
[data-testid="stCheckbox"] label {
  gap: 8px;
  align-items: center;
}
[data-testid="stCheckbox"] [data-testid="stWidgetLabel"] p {
  font-size: 0.875rem;
  font-weight: 400;
  line-height: 1.45;
  color: var(--hb-text);
}

/* Toggles (Streamlit renders them as checkbox inputs with role=switch):
   34x20 track, 16px thumb, accent when on. */
[data-testid="stCheckbox"] label:has(input[role="switch"]) {
  gap: 9px;
}
[data-testid="stCheckbox"] label:has(input[role="switch"]) > div:first-of-type {
  box-sizing: border-box;
  flex: 0 0 34px;
  width: 34px;
  height: 20px;
  padding: 2px;
  border-radius: 999px;
  background: #2b2f38;
  transition: background-color var(--hb-dur) var(--hb-ease);
}
[data-testid="stCheckbox"] label:has(input[role="switch"]) > div:first-of-type > div {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #9aa0ab;
  transition: transform var(--hb-dur) var(--hb-ease),
    background-color var(--hb-dur) var(--hb-ease);
}
[data-testid="stCheckbox"] label:has(input[role="switch"]:checked) > div:first-of-type {
  background: var(--hb-accent);
}
[data-testid="stCheckbox"] label:has(input[role="switch"]:checked) > div:first-of-type > div {
  transform: translateX(14px);
  background: var(--hb-accent-ink);
}
[data-testid="stCheckbox"] label:has(input[role="switch"]:focus-visible) > div:first-of-type {
  outline: 2px solid var(--hb-accent);
  outline-offset: 2px;
}

/* ===========================================================================
   6. Panels, forms, expanders, alerts
   =========================================================================== */
[class*="st-key-hb_panel_"] {
  gap: 10px;
  padding: 16px 18px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}

[class*="st-key-approval_"] {
  gap: 8px;
  padding: 16px 18px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}

[class*="st-key-approval_"] [data-testid="stBaseButton-secondary"] {
  border-color: rgba(229, 114, 120, 0.35);
  color: var(--hb-danger-text);
}
[class*="st-key-approval_"] [data-testid="stBaseButton-secondary"]:hover {
  border-color: rgba(229, 114, 120, 0.6);
  background: var(--hb-danger-bg);
  color: #f7cdd0;
}

[data-testid="stForm"] {
  gap: 12px;
  padding: 20px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}

[data-testid="stExpander"] {
  border: 0;
}
[data-testid="stExpander"] details {
  overflow: hidden;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}
[data-testid="stExpander"] summary {
  display: flex;
  align-items: center;
  min-height: 44px;
  padding: 8px 14px;
  border-radius: var(--hb-radius-md);
  color: var(--hb-text-2);
  font-size: 0.875rem;
  font-weight: 500;
  transition: background-color var(--hb-dur) var(--hb-ease),
    color var(--hb-dur) var(--hb-ease);
}
[data-testid="stExpander"] summary:hover {
  background: rgba(255, 255, 255, 0.03);
  color: var(--hb-text);
}
[data-testid="stExpander"] summary p {
  font-size: 0.875rem !important;
  line-height: 1.35 !important;
}
[data-testid="stExpander"] summary [data-testid="stIconMaterial"] {
  color: var(--hb-muted);
  font-size: 18px;
}
[data-testid="stExpander"] details[open] > summary {
  border-bottom: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md) var(--hb-radius-md) 0 0;
}
[data-testid="stExpanderDetails"] {
  padding: 12px 14px 14px;
}

/* Alerts: flat, tinted by meaning, same radius as every other surface. */
[data-testid="stAlertContainer"] {
  gap: 8px;
  padding: 12px 14px;
  border: 1px solid var(--hb-line);
  border-radius: 10px;
  font-size: 0.875rem;
}
[data-testid="stAlertContainer"] p,
[data-testid="stAlertContainer"] li {
  font-size: 0.875rem;
  line-height: 1.55;
}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) {
  border-color: rgba(143, 168, 255, 0.22);
  background: #121826;
}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) [data-testid="stAlertContentInfo"] {
  color: #c7d2f3;
}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) {
  border-color: rgba(76, 195, 138, 0.24);
  background: #101e18;
}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]) [data-testid="stAlertContentSuccess"] {
  color: var(--hb-ok-text);
}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) {
  border-color: rgba(216, 168, 78, 0.24);
  background: #1f1a11;
}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]) [data-testid="stAlertContentWarning"] {
  color: var(--hb-warn-text);
}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) {
  border-color: rgba(229, 114, 120, 0.26);
  background: #211317;
}
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]) [data-testid="stAlertContentError"] {
  color: var(--hb-danger-text);
}
[data-testid="stAlertContainer"] [data-testid="stMarkdownContainer"] p {
  color: inherit;
}
[data-testid="stAlertContainer"] [data-testid="stMarkdownContainer"] strong {
  color: inherit;
}

/* Generic metrics (used sparingly; dashboards use the compact stat strip). */
[data-testid="stMetric"] {
  padding: 12px 16px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}
[data-testid="stMetricLabel"] p {
  font-size: 0.8125rem;
  color: var(--hb-muted);
}
[data-testid="stMetricValue"] {
  font-size: 1.5rem;
  font-weight: 500;
  color: var(--hb-text);
  font-variant-numeric: tabular-nums;
}

/* ===========================================================================
   7. Tabs, tables and dataframes
   =========================================================================== */
[data-testid="stTabs"] [role="tablist"] {
  flex-wrap: wrap;
  gap: 4px;
  overflow-x: visible;
  border-bottom: 1px solid var(--hb-line);
}
[data-testid="stTab"] {
  min-height: 40px;
  padding: 0 12px;
  border-radius: var(--hb-radius-xs) var(--hb-radius-xs) 0 0;
  color: var(--hb-text-2);
  font-size: 0.875rem;
  font-weight: 500;
  white-space: nowrap;
  transition: color var(--hb-dur) var(--hb-ease);
}
[data-testid="stTab"] p {
  margin: 0;
  color: inherit;
  font-size: inherit !important;
  font-weight: inherit;
  line-height: 1.2;
  white-space: nowrap;
}
[data-testid="stTab"]:hover {
  color: var(--hb-text);
}
[data-testid="stTab"][aria-selected="true"] {
  color: var(--hb-text);
}
[data-testid="stTab"] .react-aria-SelectionIndicator {
  height: 2px !important;
  background: var(--hb-accent) !important;
}

/* Markdown tables (chat answers): scroll inside their own box. */
[data-testid="stMarkdownContainer"] table {
  display: block;
  max-width: 100%;
  overflow-x: auto;
  border-collapse: collapse;
  font-size: 0.875rem;
}
[data-testid="stMarkdownContainer"] table th,
[data-testid="stMarkdownContainer"] table td {
  padding: 8px 12px;
  border-bottom: 1px solid var(--hb-line);
  text-align: left;
}
[data-testid="stMarkdownContainer"] table th {
  color: var(--hb-text-2);
  font-weight: 500;
  background: var(--hb-field);
}

/* Streamlit's grid renders in its own iframe; the frame around it is ours. */
[data-testid="stDataFrame"] {
  overflow: hidden;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}

/* ===========================================================================
   8. Shared HASHBOT components
   =========================================================================== */

/* Compact stat strip (dashboards, users page). Replaces grids of big cards. */
.hb-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 0;
  margin: 0;
  overflow: hidden;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}
.hb-stat {
  display: flex;
  flex: 1 1 160px;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  margin: 0 -1px -1px 0;
  padding: 14px 16px;
  border-right: 1px solid var(--hb-line);
  border-bottom: 1px solid var(--hb-line);
  background: var(--hb-surface);
}
.hb-stat dt {
  margin: 0;
  color: var(--hb-muted);
  font-size: 0.75rem;
  line-height: 1.35;
}
.hb-stat dd {
  margin: 0;
}
.hb-stat-value {
  color: var(--hb-text);
  font-size: 1.5rem;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: -0.01em;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.hb-stat-note {
  color: var(--hb-muted);
  font-size: 0.75rem;
  line-height: 1.4;
}

/* Status language: dot + word, never an emoji. */
.hb-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--hb-text-2);
  font-size: 0.8125rem;
  font-weight: 500;
  line-height: 1.3;
  white-space: nowrap;
}
.hb-dot {
  display: inline-block;
  flex: 0 0 7px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--hb-muted);
}
.hb-status--ok .hb-dot,
.hb-dot--ok {
  background: var(--hb-ok);
}
.hb-status--err .hb-dot,
.hb-dot--err {
  background: var(--hb-danger);
}
.hb-status--warn .hb-dot,
.hb-dot--warn {
  background: var(--hb-warn);
}
.hb-status--accent .hb-dot,
.hb-dot--accent {
  background: var(--hb-accent);
}
.hb-status--ok {
  color: var(--hb-ok-text);
}
.hb-status--err {
  color: var(--hb-danger-text);
}
.hb-status--warn {
  color: var(--hb-warn-text);
}
.hb-status--accent {
  color: var(--hb-text);
}

/* Mono readout used for machine-like facts (model IDs, timestamps). */
.hb-mono {
  font-family: var(--hb-font-mono);
  font-size: 0.75rem;
  color: var(--hb-muted);
}

/* Small quiet labels: PRIMARY / OPTIONAL and similar. */
.hb-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 6px;
  border: 1px solid var(--hb-line-strong);
  border-radius: var(--hb-radius-xs);
  background: rgba(255, 255, 255, 0.03);
  color: var(--hb-text-2);
  font-family: var(--hb-font-mono);
  font-size: 0.6875rem;
  font-weight: 500;
  letter-spacing: 0.06em;
  line-height: 1.5;
  text-transform: uppercase;
  white-space: nowrap;
}

/* Responsive record table (admin dashboard events): grid rows on desktop,
   labelled blocks on narrow screens so no cell is ever clipped or scrolled. */
.hb-rtable {
  overflow: hidden;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}
.hb-rtable-head,
.hb-rtable-row {
  display: grid;
  grid-template-columns: var(--hb-cols, 1fr);
  gap: 12px;
  align-items: start;
  padding: 10px 16px;
}
.hb-rtable-head {
  border-bottom: 1px solid var(--hb-line);
  background: var(--hb-field);
  color: var(--hb-muted);
  font-size: 0.75rem;
  font-weight: 500;
  line-height: 1.4;
}
.hb-rtable-row + .hb-rtable-row {
  border-top: 1px solid var(--hb-line-subtle);
}
.hb-rtable-cell {
  min-width: 0;
  color: var(--hb-text-2);
  font-size: 0.8125rem;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.hb-rtable-cell--strong {
  color: var(--hb-text);
  font-weight: 500;
}
.hb-rtable-cell--mono {
  color: var(--hb-muted);
  font-family: var(--hb-font-mono);
  font-size: 0.75rem;
}

/* Stacked record cards for wide, free-text rows (requests, accounts, tasks).
   Reads comfortably at every width and never needs horizontal scrolling. */
.hb-rec-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.hb-rec {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  padding: 14px 16px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}
.hb-rec-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
  min-width: 0;
}
.hb-rec-title {
  min-width: 0;
  color: var(--hb-text);
  font-size: 0.875rem;
  font-weight: 500;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.hb-rec-sub {
  min-width: 0;
  color: var(--hb-muted);
  font-size: 0.75rem;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.hb-rec-sub.hb-mono,
.hb-rec-sub .hb-mono {
  font-family: var(--hb-font-mono);
  font-size: 0.75rem;
}
.hb-rec-status {
  display: inline-flex;
  margin-left: auto;
}
.hb-rec-detail {
  margin: 0;
  color: var(--hb-text-2);
  font-size: 0.8125rem;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.hb-rec-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 8px 18px;
  margin: 0;
  padding-top: 10px;
  border-top: 1px solid var(--hb-line-subtle);
}
.hb-rec-facts div {
  min-width: 0;
}
.hb-rec-facts dt {
  margin: 0 0 2px;
  color: var(--hb-muted);
  font-size: 0.6875rem;
  line-height: 1.4;
}
.hb-rec-facts dd {
  margin: 0;
  color: var(--hb-text-2);
  font-size: 0.8125rem;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.hb-rec-facts dd .hb-mono {
  font-family: var(--hb-font-mono);
  font-size: 0.75rem;
}
.hb-rec-note {
  margin: 0;
  padding: 8px 10px;
  border: 1px solid rgba(229, 114, 120, 0.3);
  border-radius: var(--hb-radius-sm);
  background: var(--hb-danger-bg);
  color: var(--hb-danger-text);
  font-size: 0.75rem;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

/* Environment registry rows: status + variable + masked value on the left,
   what the setting does and where to get it on the right. */
.hb-reg {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}
.hb-reg-row {
  display: grid;
  grid-template-columns: minmax(190px, 0.85fr) minmax(0, 1.65fr);
  gap: 8px 24px;
  padding: 12px 16px;
}
.hb-reg-row + .hb-reg-row {
  border-top: 1px solid var(--hb-line-subtle);
}
.hb-reg-key {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  min-width: 0;
}
.hb-reg-var {
  color: var(--hb-text);
  font-family: var(--hb-font-mono);
  font-size: 0.8125rem;
  font-weight: 500;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.hb-reg-value {
  color: var(--hb-muted);
  font-size: 0.75rem;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.hb-reg-value code {
  color: var(--hb-text-2);
  font-family: var(--hb-font-mono);
  font-size: 0.75rem;
}
.hb-reg-body {
  min-width: 0;
}
.hb-reg-purpose {
  margin: 0;
  color: var(--hb-text-2);
  font-size: 0.875rem;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.hb-reg-meta {
  display: grid;
  gap: 2px;
  margin: 6px 0 0;
  color: var(--hb-muted);
  font-size: 0.75rem;
  line-height: 1.5;
}
.hb-reg-meta div {
  display: flex;
  flex-wrap: wrap;
  gap: 0 5px;
  min-width: 0;
}
.hb-reg-meta dt {
  flex: 0 0 auto;
  color: var(--hb-text-2);
  font-weight: 500;
}
.hb-reg-meta dt::after {
  content: ":";
}
.hb-reg-meta dd {
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
}

/* Provider summary cards (Admin Dashboard). */
.hb-provider-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 12px;
}
.hb-pcard {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
  padding: 16px 18px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}
.hb-pcard-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px 12px;
}
.hb-pcard-name {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  color: var(--hb-text);
  font-size: 1rem;
  font-weight: 500;
  line-height: 1.3;
}
.hb-pcard-model {
  display: block;
  margin-top: 3px;
  overflow-wrap: anywhere;
}
.hb-pcard-facts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
  margin: 0;
  padding-top: 12px;
  border-top: 1px solid var(--hb-line-subtle);
}
.hb-pcard-facts div {
  min-width: 0;
}
.hb-pcard-facts dt {
  margin: 0 0 2px;
  color: var(--hb-muted);
  font-size: 0.75rem;
  line-height: 1.35;
}
.hb-pcard-facts dd {
  margin: 0;
  color: var(--hb-text-2);
  font-size: 0.8125rem;
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.hb-pcard-facts dd.hb-mono {
  font-size: 0.75rem;
}
.hb-pcard-error {
  margin: 0;
  padding: 8px 10px;
  border: 1px solid rgba(229, 114, 120, 0.3);
  border-radius: var(--hb-radius-sm);
  background: var(--hb-danger-bg);
  color: var(--hb-danger-text);
  font-size: 0.75rem;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

/* Admin Dashboard: health + Manage sit side by side on wide screens and
   stack once the columns would squeeze the action buttons. */
@media (max-width: 1100px) {
  [data-testid="stHorizontalBlock"]:has(.st-key-hb_panel_health) {
    flex-wrap: wrap;
  }
  [data-testid="stHorizontalBlock"]:has(.st-key-hb_panel_health) > [data-testid="stColumn"] {
    flex: 1 1 100% !important;
    width: 100% !important;
    min-width: 100% !important;
  }
}

/* Active credential panel on My API Configuration */
.hb-effective {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 12px 16px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}
.hb-effective-label {
  color: var(--hb-muted);
  font-size: 0.75rem;
  line-height: 1.4;
}
.hb-effective-value {
  color: var(--hb-text);
  font-size: 0.875rem;
  font-weight: 500;
  line-height: 1.4;
}
.hb-effective-value code {
  font-family: var(--hb-font-mono);
  font-size: 0.8125rem;
  color: var(--hb-text-2);
}
.hb-effective-detail {
  flex: 1 1 100%;
  margin: 0;
  color: var(--hb-muted);
  font-size: 0.8125rem;
  line-height: 1.5;
}

/* Narrow reading column for form-centric pages (API configuration). */
.hb-narrow-marker {
  display: none;
}
[data-testid="stElementContainer"]:has(.hb-narrow-marker) {
  display: none;
}
body:has(.hb-narrow-marker) [data-testid="stMainBlockContainer"] {
  max-width: 960px;
}

/* ===========================================================================
   9. Chat page
   =========================================================================== */
body:has(.hb-chat-marker) [data-testid="stMainBlockContainer"] {
  max-width: 900px;
  margin-left: auto;
  margin-right: auto;
  padding: 20px 24px 104px;
}
body:has(.hb-chat-marker) [data-testid="stBottomBlockContainer"] {
  max-width: 900px;
  margin-left: auto;
  margin-right: auto;
  padding: 0 24px 12px;
}

.hb-chat-marker {
  display: none;
}
[data-testid="stElementContainer"]:has(.hb-chat-marker) {
  display: none;
}

/* Empty chat state: a calm prompt, no orb, no floating animation. */
.hb-welcome {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 30vh;
  padding: 28px 16px 40px;
  text-align: center;
}
.hb-welcome p.hb-greeting {
  margin: 0;
  color: var(--hb-text);
  font-size: 1.5rem;
  font-weight: 500;
  line-height: 1.25;
  letter-spacing: -0.01em;
}
.hb-welcome-sub {
  max-width: 440px;
  margin: 0;
  color: var(--hb-muted);
  font-size: 0.875rem;
  line-height: 1.55;
}

body:has([data-testid="stChatMessage"]) .hb-welcome,
body:has([data-testid="stChatMessage"])
  [data-testid="stElementContainer"]:has(.hb-welcome),
body:has([class*="st-key-approval_"]) .hb-welcome,
body:has([class*="st-key-approval_"])
  [data-testid="stElementContainer"]:has(.hb-welcome) {
  display: none;
}

/* Messages */
[data-testid="stChatMessage"] {
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid transparent;
  border-radius: var(--hb-radius-md);
  transition: background-color var(--hb-dur) var(--hb-ease),
    border-color var(--hb-dur) var(--hb-ease);
}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
  border-color: var(--hb-line);
  background: var(--hb-surface);
}
[data-testid="stChatMessageContent"] {
  min-width: 0;
  max-width: 100%;
  line-height: 1.65;
}
[data-testid="stChatMessageContent"] > [data-testid="stVerticalBlock"] {
  gap: 6px;
}
[data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"] {
  overflow-wrap: anywhere;
}
[data-testid="stChatMessage"] [data-testid="stCaptionContainer"] {
  color: var(--hb-muted);
  font-size: 0.75rem;
}

/* Avatars: one neutral tile, one icon family. */
[data-testid="stChatMessageAvatarUser"],
[data-testid="stChatMessageAvatarAssistant"] {
  display: flex;
  flex: 0 0 28px;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  min-width: 28px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-sm);
  background: var(--hb-surface-2);
  color: var(--hb-text-2);
}
[data-testid^="stChatMessageAvatar"] [data-testid="stIconMaterial"] {
  color: var(--hb-text-2);
  font-size: 16px;
  line-height: 1;
}

/* Chat input: flat field, accent focus ring, no glass or heavy shadow. */
[data-testid="stBottom"] {
  background: var(--hb-bg);
}
[data-testid="stChatInput"] > div:first-child {
  border: 1px solid var(--hb-line-strong);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
  box-shadow: none;
  transition: border-color var(--hb-dur) var(--hb-ease),
    box-shadow var(--hb-dur) var(--hb-ease);
}
[data-testid="stChatInput"]:focus-within > div:first-child {
  border-color: var(--hb-accent);
  background: var(--hb-surface);
  box-shadow: 0 0 0 3px var(--hb-tint);
}
[data-testid="stChatInputTextArea"] {
  color: var(--hb-text);
  font-size: 0.9375rem;
  line-height: 1.5;
}
[data-testid="stChatInputSubmitButton"] {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  min-height: 36px;
  border-radius: var(--hb-radius-sm);
  background: transparent;
  color: var(--hb-muted);
  transition: background-color var(--hb-dur) var(--hb-ease),
    color var(--hb-dur) var(--hb-ease);
}
[data-testid="stChatInputSubmitButton"]:not([disabled]) {
  background: var(--hb-accent);
  color: var(--hb-accent-ink);
}
[data-testid="stChatInputSubmitButton"]:not([disabled]):hover {
  background: var(--hb-accent-hover);
}

/* Buttons and page links in the chat sidebar */
[data-testid="stPageLink"] a {
  color: var(--hb-accent) !important;
  font-size: 0.875rem;
  text-decoration: none !important;
}
[data-testid="stPageLink"] a:hover {
  text-decoration: underline !important;
}
[data-testid="stPageLink"] [data-testid="stIconMaterial"] {
  font-size: 18px;
  color: inherit;
}

/* ===========================================================================
   10. Authentication screen
   ---------------------------------------------------------------------------
   The router renders a zero-size marker while signed out. The sidebar and top
   bar are hidden, and the main area becomes a single 440px card centred both
   horizontally and vertically. The card keeps a fixed measure on desktop and
   goes fluid below 640px. "safe center" keeps the top of a taller card (the
   Create account tab on a short laptop) reachable by scrolling instead of
   clipping it above the viewport.
   =========================================================================== */
[class*="st-key-hb_auth_marker"] .hb-auth-marker,
.hb-auth-marker {
  display: none;
}

body:has(.hb-auth-marker) [data-testid="stSidebar"],
body:has(.hb-auth-marker) [data-testid="stHeader"],
body:has(.hb-auth-marker) [data-testid="stToolbar"] {
  display: none !important;
}

body:has(.hb-auth-marker) [data-testid="stMainBlockContainer"] {
  display: flex;
  flex-direction: column;
  justify-content: safe center;
  width: 100%;
  max-width: 480px;
  min-height: 100vh;
  min-height: 100dvh;
  margin: 0 auto;
  padding: 24px 20px;
}

body:has(.hb-auth-marker) [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
  flex: 0 0 auto;
  width: 100%;
  min-height: 0;
  height: auto;
  gap: 0;
}

.st-key-hb_auth_card {
  width: 100%;
  max-width: 440px;
  margin: 0 auto;
  gap: 10px;
  padding: 24px 32px 20px;
  border: 1px solid var(--hb-line-strong);
  border-radius: var(--hb-radius-lg);
  background: var(--hb-surface);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04),
    0 24px 56px rgba(0, 0, 0, 0.34);
}

.hb-auth-wordmark {
  color: var(--hb-text);
  font-family: var(--hb-font-mono);
  font-size: 1.25rem;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-align: center;
}

/* Logo: Streamlit sizes the image wrapper to the image itself, so centre the
   whole element container rather than relying on the image's own margins. */
.st-key-hb_auth_card [data-testid="stElementContainer"]:has([data-testid="stImage"]) {
  display: flex;
  justify-content: center;
  width: 100%;
}
/* stImage sits inside a shrink-wrapped wrapper, so stretch every link in the
   chain to the card's inner width and let the intrinsic-width image centre. */
.st-key-hb_auth_card [data-testid="stFullScreenFrame"],
.st-key-hb_auth_card [data-testid="stFullScreenFrame"] > div,
.st-key-hb_auth_card [data-testid="stImage"],
.st-key-hb_auth_card [data-testid="stImageContainer"] {
  width: 100%;
  max-width: 100%;
}
.st-key-hb_auth_card [data-testid="stImage"] {
  display: flex;
  justify-content: center;
  margin: 0;
}
.st-key-hb_auth_card [data-testid="stImage"] img {
  display: block;
  width: auto !important;
  max-width: 100%;
  height: 38px;
  max-height: 38px;
  margin: 0 auto;
  object-fit: contain;
  filter: none;
}

/* Heading block */
.hb-auth-heading {
  color: var(--hb-text);
  font-size: 1.625rem;
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: -0.02em;
  text-align: center;
}
.hb-auth-sub {
  max-width: 100%;
  margin: 6px auto 0;
  color: var(--hb-text-2);
  font-size: 0.9375rem;
  line-height: 1.5;
  text-align: center;
  text-wrap: balance;
}
/* Segmented Sign in / Create account control */
.st-key-hb_auth_card [data-testid="stTabs"] {
  margin-top: 2px;
}
.st-key-hb_auth_card [data-testid="stTabs"] [role="tablist"] {
  display: flex;
  width: 100%;
  gap: 4px;
  padding: 4px;
  border: 1px solid var(--hb-line);
  border-radius: 10px;
  background: var(--hb-bg);
}
.st-key-hb_auth_card [data-testid="stTab"] {
  display: flex;
  flex: 1 1 0;
  align-items: center;
  justify-content: center;
  width: 50%;
  min-width: 0;
  height: 40px;
  min-height: 40px;
  padding: 0 10px;
  border-radius: 7px;
  color: var(--hb-muted);
  font-size: 0.875rem;
  font-weight: 500;
  white-space: nowrap;
  transition: background-color var(--hb-dur) var(--hb-ease),
    color var(--hb-dur) var(--hb-ease);
}
.st-key-hb_auth_card [data-testid="stTab"] p {
  margin: 0;
  color: inherit;
  font-size: inherit !important;
  font-weight: inherit;
  line-height: 1;
  white-space: nowrap;
}
.st-key-hb_auth_card [data-testid="stTab"]:hover {
  color: var(--hb-text);
}
.st-key-hb_auth_card [data-testid="stTab"][aria-selected="true"] {
  background: var(--hb-surface-3);
  color: var(--hb-text);
  box-shadow: inset 0 0 0 1px var(--hb-line-strong);
}
.st-key-hb_auth_card [data-testid="stTab"] .react-aria-SelectionIndicator {
  display: none !important;
}
.st-key-hb_auth_card [data-testid="stTabPanel"] {
  padding-top: 14px;
}
.st-key-hb_auth_card [data-testid="stTabPanel"] > [data-testid="stVerticalBlock"] {
  gap: 8px;
}

/* Auth form controls: 46px fields, 15px input text, 14px labels. */
.st-key-hb_auth_card [data-testid="stWidgetLabel"] p {
  color: var(--hb-text);
  font-size: 0.875rem;
  font-weight: 550;
  line-height: 1.35;
}
.st-key-hb_auth_card [data-testid="stTextInputRootElement"] {
  min-height: 46px;
  border-color: var(--hb-line-strong);
  background: var(--hb-field);
}
.st-key-hb_auth_card [data-testid="stTextInputField"] {
  height: 44px;
  padding: 10px 12px;
  font-size: 0.9375rem;
}
/* One visibility control only: the labelled "Show password" switch below the
   field. Streamlit's built-in eye button would be a second, duplicate control. */
.st-key-hb_auth_card [data-testid="stTextInputRootElement"] > div:has(> button[aria-label]) {
  display: none !important;
}
.st-key-hb_auth_card [data-testid="stTextInputField"] {
  padding-right: 12px;
}
.st-key-hb_auth_card [data-testid="stCheckbox"] label:has(input[role="switch"]) {
  min-height: 24px;
}
.st-key-hb_auth_card [data-testid="stCheckbox"] [data-testid="stWidgetLabel"] p {
  color: var(--hb-text-2);
  font-size: 0.875rem;
  font-weight: 400;
  line-height: 1.35;
}
.st-key-hb_auth_card [class*="st-key-hashbot_"][class*="_show_password"] {
  align-self: flex-end;
  margin-top: -4px;
  margin-bottom: 0;
}
.st-key-hb_auth_card [data-testid="stButton"] button,
.st-key-hb_auth_card [data-testid="stBaseButton-primary"] {
  min-height: 48px;
  border-radius: var(--hb-radius-sm);
  font-size: 0.9375rem;
  font-weight: 600;
}
.st-key-hb_auth_card [data-testid="stButton"] {
  margin-top: 2px;
}
.st-key-hb_auth_card [data-testid="stAlertContainer"] {
  font-size: 0.875rem;
}

/* Forgot-password help: compact information, not a paragraph of tiny text. */
.hb-auth-note {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin: 0;
  padding: 9px 12px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-sm);
  background: rgba(255, 255, 255, 0.02);
}
.hb-auth-note svg {
  flex: 0 0 16px;
  width: 16px;
  height: 16px;
  margin-top: 2px;
  color: var(--hb-muted);
}
.hb-auth-note-title {
  display: block;
  margin-bottom: 1px;
  color: var(--hb-text);
  font-size: 0.8125rem;
  font-weight: 550;
  line-height: 1.4;
}
.hb-auth-note-body {
  margin: 0;
  color: var(--hb-text-2);
  font-size: 0.8125rem;
  line-height: 1.4;
}

.hb-auth-divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 0;
  color: var(--hb-muted);
  font-size: 0.75rem;
  line-height: 1.4;
}
.hb-auth-divider::before,
.hb-auth-divider::after {
  content: "";
  flex: 1 1 auto;
  height: 1px;
  background: var(--hb-line);
}

/* Google and external action links rendered as real buttons. */
.hb-oauth-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: 100%;
  min-height: 44px;
  padding: 8px 16px;
  border: 1px solid var(--hb-line-strong);
  border-radius: var(--hb-radius-sm);
  background: var(--hb-surface-2);
  color: var(--hb-text) !important;
  font-size: 0.875rem;
  font-weight: 500;
  line-height: 1.2;
  text-align: center;
  text-decoration: none !important;
  transition: background-color var(--hb-dur) var(--hb-ease),
    border-color var(--hb-dur) var(--hb-ease),
    color var(--hb-dur) var(--hb-ease);
}
.hb-oauth-btn:hover {
  border-color: rgba(255, 255, 255, 0.2);
  background: var(--hb-surface-3);
  color: var(--hb-text) !important;
}
.hb-oauth-btn:focus-visible {
  outline: 2px solid var(--hb-accent) !important;
  outline-offset: 2px;
}
.hb-oauth-btn svg {
  flex: 0 0 18px;
  width: 18px;
  height: 18px;
}
/* Google keeps its multicolour mark on a neutral surface so it fits the dark
   card and never competes with the primary Sign in button. */
.hb-oauth-google {
  border-color: var(--hb-line-strong);
  background: var(--hb-surface-2);
  color: var(--hb-text) !important;
  font-weight: 500;
}
.hb-oauth-google:hover {
  border-color: rgba(255, 255, 255, 0.22);
  background: var(--hb-surface-3);
  color: var(--hb-text) !important;
}
.hb-auth-fineprint {
  margin: 0;
  color: var(--hb-muted);
  font-size: 0.8125rem;
  line-height: 1.45;
  text-align: center;
  text-wrap: pretty;
}

/* ===========================================================================
   11. Provider configuration (My API Configuration)
   =========================================================================== */
[class*="st-key-hb_provider_"] {
  gap: 10px;
  padding: 20px 20px 16px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-md);
  background: var(--hb-surface);
}

/* Inside an expander the provider block is a section, not a nested card. */
[data-testid="stExpander"] [class*="st-key-hb_provider_"] {
  padding: 2px 0 0;
  border: 0;
  border-radius: 0;
  background: transparent;
}

.hb-provider-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  min-width: 0;
  margin-bottom: 2px;
}
.hb-provider-logo {
  display: inline-flex;
  flex: 0 0 36px;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-sm);
  background: var(--hb-surface-2);
}
.hb-provider-logo svg {
  display: block;
  width: 20px;
  height: 20px;
}
.hb-provider-title {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.hb-provider-name-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.hb-provider-title strong {
  color: var(--hb-text);
  font-size: 0.9375rem;
  font-weight: 500;
  line-height: 1.3;
}
.hb-provider-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--hb-muted);
  font-size: 0.75rem;
  line-height: 1.4;
}
.hb-provider-status {
  flex: 0 0 auto;
  margin-left: auto;
}
.hb-provider-desc {
  margin: 0;
  color: var(--hb-text-2);
  font-size: 0.875rem;
  line-height: 1.5;
}

/* Optional provider expander: a plain section header with a small OPTIONAL tag. */
.st-key-hb_optional_provider {
  margin-top: 2px;
}
.st-key-hb_optional_provider [data-testid="stExpander"] summary {
  min-height: 50px;
}
.st-key-hb_optional_provider [data-testid="stExpander"] summary p::after {
  content: "OPTIONAL";
  display: inline-block;
  margin-left: 8px;
  padding: 1px 6px;
  border: 1px solid var(--hb-line-strong);
  border-radius: var(--hb-radius-xs);
  color: var(--hb-muted);
  font-family: var(--hb-font-mono);
  font-size: 0.6875rem;
  font-weight: 500;
  letter-spacing: 0.06em;
  line-height: 1.5;
  vertical-align: 1px;
}

/* Sign-in footer */
.hb-auth-fineprint strong {
  color: var(--hb-text-2);
  font-weight: 500;
}

/* ===========================================================================
   12. Responsive
   =========================================================================== */
@media (max-width: 1000px) {
  [data-testid="stMainBlockContainer"] {
    padding: 20px 24px 64px;
  }
}

/* Streamlit swaps the sidebar for a 60px top bar (brand icon + menu button)
   at <=768px; reserve that height so page headings never sit underneath it. */
@media (max-width: 768px) {
  body:not(:has(.hb-auth-marker)) [data-testid="stMainBlockContainer"] {
    padding-top: 76px !important;
  }

  /* The mobile top bar is opaque so scrolled content never shows through the
     brand icon and menu button. */
  body:not(:has(.hb-auth-marker)) [data-testid="stHeader"] {
    background: var(--hb-bg);
    border-bottom: 1px solid var(--hb-line);
  }

  /* Record tables become labelled blocks; registry rows stack in one column. */
  .hb-rtable-head {
    display: none;
  }
  .hb-rtable-row {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 12px 14px;
  }
  .hb-rtable-cell {
    display: flex;
    gap: 8px;
  }
  .hb-rtable-cell::before {
    content: attr(data-label);
    flex: 0 0 84px;
    color: var(--hb-muted);
    font-family: var(--hb-font);
    font-size: 0.75rem;
    line-height: 1.55;
  }
  .hb-reg-row {
    grid-template-columns: 1fr;
    gap: 6px;
  }
}

@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"] {
    padding: 16px 16px 56px !important;
  }

  /* Columns stack into one column in reading order, so buttons, filters and
     form pairs never get squeezed or clipped on phones. */
  [data-testid="stHorizontalBlock"] {
    flex-wrap: wrap !important;
    gap: 10px !important;
  }
  [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
    flex: 1 1 100% !important;
    width: 100% !important;
    min-width: 100% !important;
  }

  [data-testid="stHeading"] h1 {
    font-size: 1.5rem;
  }

  .hb-stat {
    flex-basis: 140px;
    padding: 12px 14px;
  }
  .hb-stat-value {
    font-size: 1.375rem;
  }

  [data-testid="stChatMessage"] {
    padding: 8px 8px;
    gap: 8px;
  }
  [data-testid="stChatMessageAvatarUser"],
  [data-testid="stChatMessageAvatarAssistant"] {
    flex-basis: 26px;
    width: 26px;
    height: 26px;
    min-width: 26px;
  }
  .st-key-hb_conv_list {
    max-height: 30vh;
  }
  .hb-welcome {
    min-height: 26vh;
    padding: 20px 8px 28px;
  }
  .hb-welcome p.hb-greeting {
    font-size: 1.25rem;
  }

  body:has(.hb-chat-marker) [data-testid="stMainBlockContainer"] {
    padding: 14px 14px 92px;
  }
  body:has(.hb-chat-marker) [data-testid="stBottomBlockContainer"] {
    padding: 0 14px 10px;
  }

  /* Auth on phones: fluid card, slightly tighter padding, still 16px inputs. */
  body:has(.hb-auth-marker) [data-testid="stMainBlockContainer"] {
    max-width: 100%;
    min-height: 100dvh;
    justify-content: flex-start;
    padding: 16px 14px 24px;
  }
  .st-key-hb_auth_card {
    max-width: 100%;
    gap: 10px;
    padding: 22px 18px 18px;
    border-radius: var(--hb-radius-md);
    box-shadow: none;
  }
  .hb-auth-heading {
    font-size: 1.5rem;
  }
  .hb-auth-sub {
    font-size: 0.875rem;
  }
  .st-key-hb_auth_card [data-testid="stTabPanel"] {
    padding-top: 12px;
  }
  [data-testid="stForm"] {
    padding: 16px;
  }
  [class*="st-key-hb_provider_"] {
    padding: 16px 14px 14px;
  }
  [class*="st-key-hb_panel_"] {
    padding: 14px;
  }
}

/* ===========================================================================
   13. Reduced motion
   =========================================================================== */
@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    transition-duration: 0.01ms !important;
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    scroll-behavior: auto !important;
  }
}
"""

_WELCOME = """
<div class="hb-welcome">
  <p class="hb-greeting">What should HASHBOT handle?</p>
  <p class="hb-welcome-sub">Ask about your tasks, calendar, inbox or notes. Anything that changes your data waits for your approval first.</p>
</div>
"""


def apply_theme() -> None:
    """Inject the shared stylesheet.

    Called once per page from ``hashbot.ui.setup_page``. Streamlit reruns the
    whole script for every interaction, so re-injecting is expected and cheap.
    """
    st.markdown(f"<style>{_CSS}</style>", unsafe_allow_html=True)


def mark_narrow_page() -> None:
    """Narrow the content column on form-centric pages (same safe marker idea)."""
    st.markdown(
        '<span class="hb-narrow-marker" aria-hidden="true"></span>',
        unsafe_allow_html=True,
    )


def mark_chat_page() -> None:
    """Mark the current page as the chat page, so its column is narrowed.

    Streamlit has no per-page parent class to target. A zero-size span is
    written into the page and the stylesheet keys off
    ``body:has(.hb-chat-marker)``. The marker is static text and is hidden by
    the stylesheet, so it cannot affect layout or behaviour.
    """
    st.markdown(
        '<span class="hb-chat-marker" aria-hidden="true"></span>',
        unsafe_allow_html=True,
    )


def welcome_block() -> None:
    """Draw the empty-chat prompt.

    This is a static display block. The stylesheet hides it as soon as a
    ``stChatMessage`` or approval card exists, so no Python condition, session
    state, or data read is involved.
    """
    st.markdown(_WELCOME, unsafe_allow_html=True)
