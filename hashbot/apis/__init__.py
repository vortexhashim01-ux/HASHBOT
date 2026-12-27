"""Personal AI provider keys, HASHBOT-owned LLM telemetry and admin analytics.

This package is the server-side boundary for the two AI providers HASHBOT really
integrates with (Google Gemini and Anthropic Claude):

* ``providers`` - the catalog shown on "My API Configuration" (official key URL,
  beginner steps, inline logo). Everything here is a constant written by us.
* ``usage``     - HASHBOT's own request log (never provider billing data).
* ``guard``     - per-account rate limits and usage recording around an LLM client.
* ``probe``     - a real, tiny provider request used by "Test Connection".
* ``vault``     - encrypted-at-rest personal keys (Fernet ciphertext only).
* ``monitoring``- admin-only analytics API; every method checks the actor's role.
"""

from __future__ import annotations
