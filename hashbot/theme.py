"""Shared visual theme for every HASHBOT page.

How the two halves fit together:

* ``.streamlit/config.toml`` sets the dark palette, font size, and corner radii
  that Streamlit can apply natively.
* This module adds only what config cannot express: the background glow, frosted
  glass panels, the chat column width, avatars, the decorative empty-chat orb,
  and hover/focus states.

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
* Glass is used on three large surfaces only (sidebar, chat input, cards) so
  scrolling never pays for a blur on every message.
"""

from __future__ import annotations

import streamlit as st

_CSS = """
/* ===========================================================================
   Design tokens
   ---------------------------------------------------------------------------
   One dark palette, because the app is dark-first. Glass values are white at
   low opacity so they sit on the navy background without looking grey.
   =========================================================================== */
:root {
  --hb-bg: #0a0d13;
  --hb-surface: #121722;
  --hb-glass: rgba(255, 255, 255, 0.04);
  --hb-glass-hover: rgba(255, 255, 255, 0.06);
  --hb-glass-active: rgba(255, 255, 255, 0.09);
  --hb-line: rgba(255, 255, 255, 0.08);
  --hb-line-strong: rgba(255, 255, 255, 0.16);
  --hb-text: #eef2fb;
  --hb-muted: #a9b3c6;
  --hb-accent: #8fa8ff;
  --hb-accent-ink: #0b1020;
  --hb-tint: rgba(143, 168, 255, 0.14);
  --hb-tint-strong: rgba(143, 168, 255, 0.22);
  --hb-danger: #f07a80;
  --hb-radius-card: 16px;
  --hb-radius-input: 20px;
  --hb-radius-btn: 12px;
}

/* ===========================================================================
   Background
   ---------------------------------------------------------------------------
   Near-black navy with one very soft cool glow at the top. The gradient lives
   on stApp (the element that does not scroll) so the glow stays put while a
   long conversation moves underneath it.
   =========================================================================== */
[data-testid="stApp"] {
  background-color: var(--hb-bg);
  background-image:
    radial-gradient(1100px 620px at 60% -16%, rgba(143, 168, 255, 0.21), transparent 62%),
    radial-gradient(720px 480px at 88% -6%, rgba(124, 231, 217, 0.08), transparent 60%);
  background-repeat: no-repeat;
  background-attachment: fixed;
}

/* Streamlit paints the view container too; let the glow show through. */
[data-testid="stAppViewContainer"],
[data-testid="stMain"] {
  background: transparent;
}

/* The top bar floats over the glow instead of painting a solid strip. */
[data-testid="stHeader"] {
  background: transparent;
}

/* ===========================================================================
   Typography
   =========================================================================== */

/* Page titles: light weight and tight tracking, the calm reference look. */
[data-testid="stHeading"] h1 {
  font-weight: 500;
  letter-spacing: -0.02em;
}

/* Captions are helper text: muted, small, still above 4.5:1. */
[data-testid="stCaptionContainer"] {
  color: var(--hb-muted);
  font-size: 0.83rem;
  line-height: 1.5;
}

/* Trim the default paragraph gap inside chat bubbles so long answers read as
   one block instead of disconnected lines. */
[data-testid="stMarkdownContainer"] > p {
  margin-bottom: 0.55rem;
}
[data-testid="stMarkdownContainer"] > p:last-child {
  margin-bottom: 0;
}

/* The wordmark is dark navy artwork. On the near-black sidebar half of it
   would vanish, so it is drawn as a white silhouette. The asset itself is
   untouched. */
img[data-testid="stSidebarLogo"],
img[data-testid="stHeaderLogo"],
[data-testid="stSidebarLogo"] img,
[data-testid="stHeaderLogo"] img {
  filter: brightness(0) invert(1);
}

/* ===========================================================================
   Sidebar glass panel
   ---------------------------------------------------------------------------
   The sidebar is 281px wide by default, which is the requested ~280px, so its
   width is left to Streamlit (its collapse behaviour keeps working).
   =========================================================================== */
[data-testid="stSidebar"] {
  background: linear-gradient(
    180deg,
    rgba(255, 255, 255, 0.06) 0%,
    rgba(255, 255, 255, 0.03) 100%
  );
  border-right: 1px solid var(--hb-line);
  backdrop-filter: blur(24px) saturate(140%);
  -webkit-backdrop-filter: blur(24px) saturate(140%);
}

/* Browsers without backdrop-filter get a solid panel instead of a transparent
   one, so text never sits unreadably over the glow. */
@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {
  [data-testid="stSidebar"] {
    background: #0e1219;
  }
  [data-testid="stChatInput"] > div:first-child,
  [data-testid="stForm"],
  [data-testid="stExpander"] details,
  [class*="st-key-approval_"] {
    background: #121722;
  }
}

/* Brand caption under the wordmark: a signature line, not a label. */
.st-key-hb_brand [data-testid="stCaptionContainer"] {
  font-size: 0.76rem;
  line-height: 1.45;
  color: var(--hb-muted);
}

/* "New chat" is the single primary action: a compact accent pill with a soft
   glow. It is still the same type="primary" button in the code. */
[data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {
  border-radius: 999px;
  min-height: 42px;
  box-shadow: 0 8px 24px rgba(143, 168, 255, 0.22);
}

/* Conversation list scrolls in its own area so the brand and New chat stay
   visible. 38vh leaves room for the page links above it. */
.st-key-hb_conv_list {
  max-height: 38vh;
  overflow-y: auto;
  padding-right: 4px;
  overscroll-behavior: contain;
}

/* Rows are quiet list items, never a stack of coloured buttons. */
.st-key-hb_conv_list [data-testid="stBaseButton-secondary"],
.st-key-hb_conv_list [data-testid="stBaseButton-primary"] {
  justify-content: flex-start;
  text-align: left;
  padding: 0.3rem 0.6rem;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 10px;
  box-shadow: none;
  color: var(--hb-text);
  font-weight: 400;
}

.st-key-hb_conv_list [data-testid="stBaseButton-secondary"]:hover {
  background: var(--hb-glass-hover);
  border-color: transparent;
}

/* Selected conversation: glass highlight plus a thin accent bar on the left.
   Selection itself is unchanged (`type="primary"` is still used in app.py). */
.st-key-hb_conv_list [data-testid="stBaseButton-primary"] {
  background: var(--hb-glass-active);
  border-color: transparent;
  box-shadow: inset 3px 0 0 var(--hb-accent);
  font-weight: 500;
}
.st-key-hb_conv_list [data-testid="stBaseButton-primary"]:hover {
  background: var(--hb-tint);
}

/* Labels stay on one line with an ellipsis; the full title is already the
   button's help tooltip. Short labels must also sit on the left. */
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

/* Page links: one hover style, one active style (aria-current is set by
   Streamlit), so two items can never look selected. */
[data-testid="stSidebarNavLink"] {
  margin: 1px 0.25rem;
  padding: 0.45rem 0.55rem;
  border-radius: 10px;
  color: var(--hb-muted);
  transition: background-color 140ms ease, color 140ms ease;
}
[data-testid="stSidebarNavLink"] span {
  color: inherit;
}
[data-testid="stSidebarNavLink"]:hover {
  background: var(--hb-glass-hover);
  color: var(--hb-text);
}
[data-testid="stSidebarNavLink"][aria-current="page"] {
  background: var(--hb-glass-active);
  color: var(--hb-text);
  font-weight: 500;
  box-shadow: inset 3px 0 0 var(--hb-accent);
}

/* Sidebar captions ("Model:", "Timezone:", "Conversations") are reference
   text, so they stay small and muted. */
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
  font-size: 0.76rem;
}

/* ===========================================================================
   Chat column
   ---------------------------------------------------------------------------
   A wide Streamlit page stretches text to the whole window. The chat page writes
   a zero-size `hb-chat-marker` span and only that page is narrowed. Browsers
   without :has() keep the wide layout, which is a safe fallback.
   =========================================================================== */
body:has(.hb-chat-marker) [data-testid="stMainBlockContainer"],
body:has(.hb-chat-marker) [data-testid="stBottomBlockContainer"] {
  max-width: 860px;
  margin-left: auto;
  margin-right: auto;
}

/* The marker itself must occupy no space. */
.hb-chat-marker {
  display: none;
}
[data-testid="stElementContainer"]:has(.hb-chat-marker) {
  display: none;
}

/* ===========================================================================
   Empty-chat welcome (decorative only)
   ---------------------------------------------------------------------------
   The orb is built entirely from CSS gradients - no image file, no external
   resource. The block is always in the page and CSS removes it as soon as a
   chat message exists, so no Python branch or session state is involved.
   =========================================================================== */
.hb-welcome {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 1.5rem;
  min-height: 44vh;
  padding: 2rem 1rem 3rem;
  text-align: center;
}

/* Hide the whole element wrapper (not just the inner div) so no leftover gap
   remains above the first message. A pending approval card also means the chat
   is no longer an empty welcome screen. */
body:has([data-testid="stChatMessage"]) .hb-welcome,
body:has([data-testid="stChatMessage"])
  [data-testid="stElementContainer"]:has(.hb-welcome),
body:has([class*="st-key-approval_"]) .hb-welcome,
body:has([class*="st-key-approval_"])
  [data-testid="stElementContainer"]:has(.hb-welcome) {
  display: none;
}

/* The single multicolour element: a soft iridescent sphere. */
.hb-orb {
  position: relative;
  width: 96px;
  height: 96px;
  border-radius: 50%;
  background:
    radial-gradient(circle at 32% 28%, rgba(255, 255, 255, 0.95), rgba(255, 255, 255, 0) 36%),
    radial-gradient(circle at 68% 26%, #9fd8ff, rgba(159, 216, 255, 0) 46%),
    radial-gradient(circle at 34% 72%, #c6a8ff, rgba(198, 168, 255, 0) 52%),
    radial-gradient(circle at 72% 70%, #7cf0db, rgba(124, 240, 219, 0) 55%),
    linear-gradient(145deg, #8fa8ff 0%, #b39cff 48%, #6fe6d6 100%);
  box-shadow:
    0 0 40px rgba(143, 168, 255, 0.45),
    0 0 90px rgba(143, 168, 255, 0.22),
    inset -10px -12px 26px rgba(10, 13, 19, 0.35),
    inset 8px 10px 22px rgba(255, 255, 255, 0.45);
  animation: hb-float 10s ease-in-out infinite;
}

/* A soft specular highlight on top of the gradient. */
.hb-orb::after {
  content: "";
  position: absolute;
  inset: 14%;
  border-radius: 50%;
  background: radial-gradient(
    circle at 35% 30%,
    rgba(255, 255, 255, 0.55),
    rgba(255, 255, 255, 0) 60%
  );
  filter: blur(6px);
}

@keyframes hb-float {
  0%,
  100% {
    transform: translateY(0);
  }
  50% {
    transform: translateY(-8px);
  }
}

/* The greeting lives inside Streamlit's markdown paragraph, so the class is
   combined with the wrapper to win over Streamlit's own paragraph size. */
.hb-welcome p.hb-greeting {
  margin: 0;
  color: var(--hb-text);
  font-size: clamp(1.5rem, 3.2vw, 2.2rem);
  font-weight: 300;
  line-height: 1.25;
  letter-spacing: -0.02em;
}

/* ===========================================================================
   Chat messages
   =========================================================================== */

/* Halve the default padding for a tighter rhythm. No blur here: a long chat
   would pay for it on every row. */
[data-testid="stChatMessage"] {
  padding: 0.5rem 0.65rem;
  gap: 0.65rem;
  border: 1px solid transparent;
  border-radius: var(--hb-radius-card);
  transition: background-color 140ms ease, border-color 140ms ease;
}

/* User messages get the glass card; assistant answers stay clean text.
   `:has()` reads the avatar Streamlit already renders. */
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
  background: var(--hb-glass);
  border-color: var(--hb-line);
}

/* Keep the caption under an assistant answer close to its text. */
[data-testid="stChatMessageContent"] > [data-testid="stVerticalBlock"] {
  gap: 0.35rem;
}

[data-testid="stChatMessageContent"] {
  min-width: 0;
  max-width: 100%;
  font-size: 0.95rem;
  line-height: 1.65;
}

/* Long words, URLs, and Hinglish run-ons wrap instead of widening the page. */
[data-testid="stChatMessageContent"] [data-testid="stMarkdownContainer"] {
  overflow-wrap: anywhere;
}

/* Tool status lines ("Using tool: ...") are small muted captions. */
[data-testid="stChatMessage"] [data-testid="stCaptionContainer"] {
  font-size: 0.78rem;
  color: var(--hb-muted);
}

/* ===========================================================================
   Avatars
   ---------------------------------------------------------------------------
   Both roles share one monochrome glass circle; the material icon (person /
   smart_toy) still tells them apart.
   =========================================================================== */
[data-testid="stChatMessageAvatarUser"],
[data-testid="stChatMessageAvatarAssistant"] {
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  min-width: 30px;
  border-radius: 999px;
  background: var(--hb-glass-active);
  border: 1px solid var(--hb-line);
  color: var(--hb-accent);
  align-items: center;
  justify-content: center;
}

[data-testid^="stChatMessageAvatar"] [data-testid="stIconMaterial"] {
  font-size: 17px;
  line-height: 1;
  color: var(--hb-accent);
}

/* ===========================================================================
   Chat input
   ---------------------------------------------------------------------------
   One large glass box, neutral at rest, accent only while focused. The visible
   box is the first child of stChatInput in Streamlit 1.67.
   =========================================================================== */
[data-testid="stChatInput"] > div:first-child {
  background: var(--hb-glass);
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-input);
  backdrop-filter: blur(20px) saturate(140%);
  -webkit-backdrop-filter: blur(20px) saturate(140%);
  box-shadow: 0 18px 48px rgba(0, 0, 0, 0.42);
  transition: border-color 140ms ease, box-shadow 140ms ease,
    background-color 140ms ease;
}

[data-testid="stChatInput"]:focus-within > div:first-child {
  border-color: var(--hb-accent);
  box-shadow: 0 0 0 3px var(--hb-tint), 0 18px 48px rgba(0, 0, 0, 0.42);
}

[data-testid="stChatInputTextArea"]::placeholder {
  color: var(--hb-muted);
}

/* A soft fade above the input so scrolling text never collides with it. */
[data-testid="stBottom"] {
  background: linear-gradient(
    to top,
    rgba(10, 13, 19, 0.98) 34%,
    rgba(10, 13, 19, 0.72) 66%,
    rgba(10, 13, 19, 0) 100%
  );
}

/* Round send button: quiet while empty, solid accent with dark ink once there
   is something to send. */
[data-testid="stChatInputSubmitButton"] {
  border-radius: 999px;
  color: var(--hb-muted);
}
[data-testid="stChatInputSubmitButton"]:not([disabled]) {
  background: var(--hb-accent);
  color: var(--hb-accent-ink);
}
[data-testid="stChatInputSubmitButton"]:not([disabled]):hover {
  filter: brightness(1.08);
}

/* ===========================================================================
   Buttons
   =========================================================================== */

/* Touch targets: every real button is at least 40px tall. */
[data-testid="stButton"] button,
[data-testid="stPopoverButton"],
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-secondary"],
[data-testid="stChatInputSubmitButton"] {
  min-height: 40px;
}

[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-secondary"] {
  border-radius: var(--hb-radius-btn);
  transition: background-color 140ms ease, border-color 140ms ease,
    color 140ms ease, box-shadow 140ms ease;
}

/* The one accent colour. Dark ink is used on the fill: white on #8FA8FF only
   reaches 2.3:1, dark ink reaches 8.1:1. */
[data-testid="stBaseButton-primary"] {
  background: var(--hb-accent);
  border: 1px solid var(--hb-accent);
  color: var(--hb-accent-ink);
  font-weight: 600;
  box-shadow: none;
}
[data-testid="stBaseButton-primary"] p,
[data-testid="stBaseButton-primary"] [data-testid="stMarkdownContainer"] {
  color: inherit;
}
[data-testid="stBaseButton-primary"]:hover {
  background: var(--hb-accent);
  border-color: var(--hb-accent);
  color: var(--hb-accent-ink);
  filter: brightness(1.07);
}

/* Neutral buttons: glass, never a second highlight. */
[data-testid="stBaseButton-secondary"] {
  background: var(--hb-glass);
  border: 1px solid var(--hb-line);
  color: var(--hb-text);
  box-shadow: none;
}
[data-testid="stBaseButton-secondary"]:hover {
  background: var(--hb-glass-hover);
  border-color: var(--hb-line-strong);
  color: var(--hb-text);
}

/* Disabled means "not available yet", not "error": fade, do not recolour. */
[data-testid="stBaseButton-primary"]:disabled,
[data-testid="stBaseButton-secondary"]:disabled {
  opacity: 0.5;
  filter: none;
}

/* Visible keyboard focus everywhere, including link-style sidebar rows. */
button:focus-visible,
a:focus-visible,
input:focus-visible,
textarea:focus-visible,
[role="tab"]:focus-visible,
[data-testid="stSidebarNavLink"]:focus-visible {
  outline: 2px solid var(--hb-accent);
  outline-offset: 2px;
}

/* ===========================================================================
   Cards on every page
   ---------------------------------------------------------------------------
   Approval cards get a keyed container class in Python, which lets them share
   the card look without a fragile nth-child selector.
   =========================================================================== */
[class*="st-key-approval_"] {
  background: var(--hb-glass);
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-card);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  padding: 1rem 1.1rem;
}

/* Reject inside an approval card is destructive: danger outline, not a second
   accent button. */
[class*="st-key-approval_"] [data-testid="stBaseButton-secondary"] {
  border-color: rgba(240, 122, 128, 0.45);
  color: #f6bfc2;
}
[class*="st-key-approval_"] [data-testid="stBaseButton-secondary"]:hover {
  background: rgba(240, 122, 128, 0.08);
  border-color: rgba(240, 122, 128, 0.7);
  color: #ffd7d9;
}

/* Forms (Settings) and expanders (Environment, Reminders) are cards too. */
[data-testid="stForm"] {
  background: var(--hb-glass);
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-card);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  padding: 1rem 1.1rem;
}

[data-testid="stExpander"] details {
  background: var(--hb-glass);
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-card);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  overflow: hidden;
}

/* Alerts share the card radius and a hairline border. */
[data-testid="stAlertContainer"] {
  border-radius: 14px;
}

/* ===========================================================================
   Tabs, tables, code
   =========================================================================== */
[data-testid="stTabs"] [role="tablist"] {
  gap: 0.25rem;
  border-bottom: 1px solid var(--hb-line);
}
[data-testid="stTab"] {
  min-height: 40px;
  padding: 0 0.75rem;
  border-radius: 10px 10px 0 0;
  color: var(--hb-muted);
}
[data-testid="stTab"][aria-selected="true"] {
  background: var(--hb-glass);
  color: var(--hb-text);
  box-shadow: inset 0 -2px 0 var(--hb-accent);
}

/* Tables inside chat answers scroll in their own box instead of widening the
   page. Cells get comfortable padding and a hairline separator. */
[data-testid="stMarkdownContainer"] table {
  display: block;
  max-width: 100%;
  overflow-x: auto;
  border-collapse: collapse;
}
[data-testid="stMarkdownContainer"] table th,
[data-testid="stMarkdownContainer"] table td {
  padding: 0.5rem 0.7rem;
  border-bottom: 1px solid var(--hb-line);
}

/* Code blocks scroll horizontally; inline code may break mid-token. */
[data-testid="stCode"],
[data-testid="stMarkdownPre"] {
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-btn);
}
[data-testid="stCode"] pre,
[data-testid="stMarkdownPre"] pre {
  overflow-x: auto;
}
[data-testid="stMarkdownContainer"] code {
  overflow-wrap: anywhere;
}

/* Dataframes: the grid itself renders in an iframe, so only the frame around
   it can be rounded here; colours come from the theme config. */
[data-testid="stDataFrame"] {
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-btn);
  overflow: hidden;
}

/* ===========================================================================
   Scrollbars and motion
   =========================================================================== */
* {
  scrollbar-width: thin;
  scrollbar-color: rgba(255, 255, 255, 0.18) transparent;
}
::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}
::-webkit-scrollbar-track {
  background: transparent;
}
::-webkit-scrollbar-thumb {
  background-color: rgba(255, 255, 255, 0.18);
  border-radius: 8px;
}
::-webkit-scrollbar-thumb:hover {
  background-color: rgba(255, 255, 255, 0.3);
}

/* Respect the OS "reduce motion" setting: the orb stops floating and all
   transitions become instant. */
@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    transition-duration: 0.01ms !important;
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    scroll-behavior: auto !important;
  }
  .hb-orb {
    animation: none;
  }
}

/* ===========================================================================
   Sign-in page
   ---------------------------------------------------------------------------
   The router writes a zero-size marker while the sign-in screen is shown, so
   the empty sidebar and the normal content width are replaced by one centred
   card. Selectors are stable test ids and keyed-container classes only.
   =========================================================================== */
body:has(.hb-auth-marker) [data-testid="stSidebar"] {
  display: none;
}
body:has(.hb-auth-marker) [data-testid="stHeader"] {
  display: none;
}
body:has(.hb-auth-marker) [data-testid="stMainBlockContainer"] {
  max-width: 900px;
  margin: 0 auto;
  padding-top: 2.75rem;
}
.st-key-hb_auth_card {
  background:
    radial-gradient(520px 220px at 12% -8%, rgba(143, 168, 255, 0.16), transparent 70%),
    linear-gradient(180deg, rgba(255, 255, 255, 0.06), rgba(255, 255, 255, 0.025));
  border: 1px solid var(--hb-line-strong);
  border-radius: 26px;
  padding: 2rem 2.3rem 1.7rem;
  box-shadow: 0 34px 100px rgba(0, 0, 0, 0.5), inset 0 1px 0 rgba(255, 255, 255, 0.06);
  backdrop-filter: blur(20px) saturate(140%);
  -webkit-backdrop-filter: blur(20px) saturate(140%);
}
.st-key-hb_auth_card [data-testid="stImage"] img {
  max-height: 62px;
  width: auto;
  margin: 0 auto 0.35rem;
  display: block;
  filter: brightness(0) invert(1);
}
.hb-auth-wordmark {
  font-size: 1.6rem;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-align: center;
  color: var(--hb-text);
  margin-bottom: 0.4rem;
}
.hb-auth-heading {
  text-align: center;
  font-size: clamp(1.35rem, 2.6vw, 1.7rem);
  font-weight: 500;
  letter-spacing: -0.02em;
  color: var(--hb-text);
  margin-top: 0.2rem;
}
.hb-auth-sub {
  text-align: center;
  color: var(--hb-muted);
  font-size: 0.9rem;
  line-height: 1.55;
  max-width: 34rem;
  margin: 0.35rem auto 1.1rem;
}
.st-key-hb_auth_card [data-testid="stTabs"] [role="tablist"] {
  justify-content: center;
  margin-bottom: 0.35rem;
}
.st-key-hb_auth_card [data-testid="stTabs"] button {
  font-weight: 500;
  flex: 1 1 0;
  justify-content: center;
}
.hb-auth-divider {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin: 1rem 0 0.35rem;
  color: var(--hb-muted);
  font-size: 0.78rem;
  letter-spacing: 0.02em;
}
.hb-auth-divider::before,
.hb-auth-divider::after {
  content: "";
  flex: 1 1 auto;
  height: 1px;
  background: var(--hb-line);
}
.hb-oauth-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.6rem;
  width: 100%;
  min-height: 46px;
  margin: 0.4rem 0 0.6rem;
  padding: 0.7rem 1rem;
  border-radius: var(--hb-radius-btn);
  background: var(--hb-accent);
  color: var(--hb-accent-ink) !important;
  font-weight: 600;
  font-size: 0.98rem;
  text-decoration: none !important;
  transition: filter 120ms ease, transform 120ms ease;
}
.hb-oauth-btn:hover {
  filter: brightness(1.08);
  transform: translateY(-1px);
}
.hb-oauth-btn:focus-visible {
  outline: 2px solid var(--hb-accent);
  outline-offset: 3px;
}
.hb-oauth-google {
  background: #ffffff;
  color: #1f1f1f !important;
  border: 1px solid rgba(255, 255, 255, 0.25);
}
.hb-google-g {
  font-weight: 700;
  font-size: 1.1rem;
  color: #4285f4;
}
@media (max-width: 640px) {
  body:has(.hb-auth-marker) [data-testid="stMainBlockContainer"] {
    padding-top: 1.2rem;
  }
  .st-key-hb_auth_card {
    padding: 1.4rem 1.05rem 1.1rem;
    border-radius: 20px;
  }
}

/* ===========================================================================
   Provider cards and API key links
   ---------------------------------------------------------------------------
   Used on My API Configuration and the admin monitoring pages. Provider logos
   are constant inline SVGs from hashbot/apis/providers.py.
   =========================================================================== */
[class*="st-key-hb_provider_"] {
  background: var(--hb-glass);
  border: 1px solid var(--hb-line);
  border-radius: var(--hb-radius-card);
  padding: 0.4rem 0.35rem;
}
.hb-provider-head {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-bottom: 0.15rem;
}
.hb-provider-logo {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  flex: 0 0 46px;
  border-radius: 13px;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid var(--hb-line);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.06);
}
.hb-provider-title {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
  min-width: 0;
}
.hb-provider-title strong {
  font-size: 1.08rem;
  font-weight: 600;
  color: var(--hb-text);
}
.hb-provider-tag {
  font-size: 0.78rem;
  color: var(--hb-muted);
}
.st-key-hb_api_effective {
  background: rgba(143, 168, 255, 0.07);
  border: 1px solid rgba(143, 168, 255, 0.28);
  border-radius: var(--hb-radius-card);
  padding: 0.85rem 1rem;
}
.hb-key-get {
  display: inline-flex;
  align-items: baseline;
  gap: 0.15rem;
  margin: 0.25rem 0 0.15rem;
  padding: 0.5rem 0.85rem;
  border-radius: var(--hb-radius-btn);
  background: var(--hb-tint);
  border: 1px solid rgba(143, 168, 255, 0.35);
  color: var(--hb-text) !important;
  font-weight: 600;
  font-size: 0.92rem;
  text-decoration: none !important;
  transition: background-color 120ms ease, border-color 120ms ease;
}
.hb-key-get:hover {
  background: var(--hb-tint-strong);
  border-color: var(--hb-accent);
}
.hb-key-get:focus-visible {
  outline: 2px solid var(--hb-accent);
  outline-offset: 2px;
}
.hb-key-get-sub {
  font-weight: 400;
  font-size: 0.8rem;
  color: var(--hb-muted);
}

/* ===========================================================================
   Small screens
   ---------------------------------------------------------------------------
   Below 640px the default page padding is too generous and leaves a narrow
   reading column. Tighten padding, bubbles, avatars, and the orb so 360px
   phones stay usable.
   =========================================================================== */
@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"],
  [data-testid="stBottomBlockContainer"] {
    padding-left: 0.9rem !important;
    padding-right: 0.9rem !important;
  }
  [data-testid="stChatMessage"] {
    padding: 0.45rem 0.5rem;
    gap: 0.5rem;
  }
  [data-testid="stChatMessageAvatarUser"],
  [data-testid="stChatMessageAvatarAssistant"] {
    width: 26px;
    height: 26px;
    min-width: 26px;
  }
  .st-key-hb_conv_list {
    max-height: 32vh;
  }
  .hb-welcome {
    min-height: 34vh;
    gap: 1.1rem;
    padding: 1.5rem 0.5rem 2rem;
  }
  .hb-orb {
    width: 72px;
    height: 72px;
  }
  [data-testid="stChatInput"] > div:first-child {
    border-radius: 18px;
  }
}
"""

_WELCOME = """
<div class="hb-welcome">
  <div class="hb-orb" aria-hidden="true"></div>
  <p class="hb-greeting">How can I help you today?</p>
</div>
"""


def apply_theme() -> None:
    """Inject the shared stylesheet.

    Called once per page from ``hashbot.ui.setup_page``. Streamlit reruns the
    whole script for every interaction, so re-injecting is expected and cheap.
    """
    st.markdown(f"<style>{_CSS}</style>", unsafe_allow_html=True)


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
    """Draw the decorative empty-chat orb and greeting.

    This is a static display block. The stylesheet hides it as soon as a
    ``stChatMessage`` exists, so no Python condition, session state, or data
    read is involved.
    """
    st.markdown(_WELCOME, unsafe_allow_html=True)
