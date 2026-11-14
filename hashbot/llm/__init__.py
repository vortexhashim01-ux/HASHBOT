"""LLM package: provider-independent interface, Gemini and Claude clients."""

from hashbot.llm.client import LLMClient, LLMError, StreamComplete, TextDelta
from hashbot.llm.prompts import build_system_prompt

__all__ = ["LLMClient", "LLMError", "StreamComplete", "TextDelta", "build_system_prompt"]
