"""Catalog of the AI providers HASHBOT actually supports.

Only Gemini and Anthropic have real integrations in this codebase, so they are
the only entries here. The console URLs, steps and logos are constants written
by us (never interpolated with user input), which is why the UI can render them
safely. Tests assert that the URLs point at the official key pages.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Inline logos (constant SVG). They sit on a neutral tile so both providers
#: read well on the dark theme without loading anything from the network.
_GEMINI_LOGO = (
    '<svg viewBox="0 0 24 24" width="28" height="28" role="img" '
    'aria-label="Google Gemini" xmlns="http://www.w3.org/2000/svg">'
    '<path d="M12 2.5c.6 4.7 4.8 9 9.5 9.5-4.7.6-8.9 4.8-9.5 9.5-.6-4.7-4.8-8.9-9.5-9.5 '
    '4.7-.5 8.9-4.8 9.5-9.5Z" fill="#8ab4f8"/>'
    '<path d="M19.2 3.2c.2 1.9 1.7 3.4 3.6 3.6-1.9.2-3.4 1.7-3.6 3.6-.2-1.9-1.7-3.4-3.6-3.6 '
    '1.9-.2 3.4-1.7 3.6-3.6Z" fill="#c58af9"/>'
    "</svg>"
)

_ANTHROPIC_LOGO = (
    '<svg viewBox="0 0 24 24" width="28" height="28" role="img" '
    'aria-label="Anthropic Claude" xmlns="http://www.w3.org/2000/svg">'
    '<rect x="1" y="1" width="22" height="22" rx="6" fill="#2b1d17"/>'
    '<path d="M6.4 18.2 11 5.8h2.2l4.6 12.4h-2.3l-1-2.9H9.7l-1 2.9H6.4Zm3.7-4.8h3.7l-1.8-5.2-1.9 5.2Z" '
    'fill="#e8926c"/>'
    "</svg>"
)


@dataclass(frozen=True)
class ProviderInfo:
    key: str
    name: str
    short_name: str
    tagline: str
    description: str
    key_env: str
    model_env: str
    key_hint: str
    placeholder: str
    console_url: str
    docs_url: str
    console_label: str
    guide_steps: tuple[str, ...]
    tips: tuple[str, ...]
    logo_svg: str
    accent: str

    @property
    def masked_label(self) -> str:
        return f"{self.name} API key"


PROVIDERS: dict[str, ProviderInfo] = {
    "gemini": ProviderInfo(
        key="gemini",
        name="Google Gemini",
        short_name="Gemini",
        tagline="Free tier available",
        description=(
            "Google's Gemini models. A free API key from Google AI Studio is enough "
            "to chat, reply to email and run automations."
        ),
        key_env="GEMINI_API_KEY",
        model_env="GEMINI_MODEL",
        key_hint="Usually starts with AIza or AQ.",
        placeholder="Paste your Gemini API key",
        console_url="https://aistudio.google.com/app/apikey",
        docs_url="https://ai.google.dev/gemini-api/docs/api-key",
        console_label="Google AI Studio",
        guide_steps=(
            "Open the Google AI Studio API keys page (use the Get API Key button below).",
            "Sign in with your Google account and accept the terms if you are asked to.",
            'Click "Create API key".',
            "Choose an existing Google Cloud project, or let AI Studio create a new one for you.",
            "Wait a few seconds for the key to appear.",
            "Copy the key. Gemini keys usually start with AIza or AQ.",
            "Keep it private - do not share it, email it or paste it into chats or screenshots.",
            "Come back to HASHBOT and open My API Configuration.",
            "Paste the key into the Google Gemini field and click Save key.",
            "Click Test Connection to confirm the key really works.",
            "If the test fails, check that you copied the whole key and that the Gemini API is "
            "available for your project and region.",
        ),
        tips=(
            "On the free tier Google may use your content to improve its products; the paid "
            "tier opts out.",
            "You can create or revoke keys any time in Google AI Studio.",
        ),
        logo_svg=_GEMINI_LOGO,
        accent="#8ab4f8",
    ),
    "anthropic": ProviderInfo(
        key="anthropic",
        name="Anthropic Claude",
        short_name="Claude",
        tagline="Pay-as-you-go",
        description=(
            "Anthropic's Claude models through the Claude Developer Platform. API billing "
            "is separate from a Claude subscription."
        ),
        key_env="ANTHROPIC_API_KEY",
        model_env="ANTHROPIC_MODEL",
        key_hint="Usually starts with sk-ant-.",
        placeholder="Paste your Anthropic API key",
        console_url="https://platform.claude.com/keys/api-keys",
        docs_url="https://platform.claude.com/docs/en/get-api-key",
        console_label="Claude Developer Platform",
        guide_steps=(
            "Open the Claude Developer Platform API keys page (use the Get API Key button below).",
            "Sign in to your Claude Console account, or create one if you do not have one yet.",
            'Click "Create key".',
            'When asked where the key will be used, choose "Somewhere else".',
            "Give the key a name, choose an expiry and pick the linked account and scope as "
            "your organisation requires.",
            "Create the key and copy it straight away - it is shown only once and usually "
            "starts with sk-ant-.",
            "Keep it private, and add credit or a payment method to your Console account; API "
            "billing is separate from a Claude subscription.",
            "Come back to HASHBOT and open My API Configuration.",
            "Paste the key into the Anthropic Claude field and click Save key.",
            "Click Test Connection to confirm the key works with the configured model.",
        ),
        tips=(
            "The full key is shown only once. If you lose it, create a new key and remove the "
            "old one in the Console.",
            "You can revoke a key on the same API keys page at any time.",
        ),
        logo_svg=_ANTHROPIC_LOGO,
        accent="#e8926c",
    ),
}

PROVIDER_ORDER: tuple[str, ...] = ("gemini", "anthropic")


def get_provider(key: str) -> ProviderInfo:
    info = PROVIDERS.get((key or "").strip().lower())
    if info is None:
        raise KeyError(f"Unknown AI provider: {key!r}")
    return info


def other_provider(key: str) -> str:
    """The other supported provider (used for a USER's own-key fallback)."""
    return "anthropic" if (key or "").strip().lower() == "gemini" else "gemini"


__all__ = [
    "PROVIDERS",
    "PROVIDER_ORDER",
    "ProviderInfo",
    "get_provider",
    "other_provider",
]
