"""Thin wrapper around the Groq SDK so the rest of the app (and the tests) don't depend on it directly."""

from __future__ import annotations

from typing import Iterator, Protocol

from .config import get_settings


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def complete(self, messages: list[dict], *, json_mode: bool = False, max_tokens: int = 2048,
                 temperature: float = 0.3) -> str: ...

    def stream(self, messages: list[dict], *, max_tokens: int = 2048,
               temperature: float = 0.3) -> Iterator[str]: ...


class GroqLLM:
    def __init__(self, api_key: str, model: str):
        from groq import Groq

        if not api_key:
            raise LLMError("GROQ_API_KEY is not set. Add it to backend/.env and restart the server.")
        self.client = Groq(api_key=api_key)
        self.model = model

    def _wrap(self, exc: Exception) -> LLMError:
        msg = str(exc)
        if "rate_limit" in msg or "429" in msg:
            return LLMError("Groq rate limit reached. Wait a moment and try again, or pick fewer pages/questions.")
        if "401" in msg or "invalid_api_key" in msg:
            return LLMError("Groq rejected the API key. Check GROQ_API_KEY in backend/.env.")
        return LLMError(f"Groq request failed: {msg}")

    def complete(self, messages, *, json_mode=False, max_tokens=2048, temperature=0.3) -> str:
        kwargs = {}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        try:
            resp = self.client.chat.completions.create(
                model=self.model, messages=messages, max_tokens=max_tokens,
                temperature=temperature, **kwargs,
            )
        except Exception as exc:  # noqa: BLE001
            raise self._wrap(exc) from exc
        return resp.choices[0].message.content or ""

    def stream(self, messages, *, max_tokens=2048, temperature=0.3):
        try:
            resp = self.client.chat.completions.create(
                model=self.model, messages=messages, max_tokens=max_tokens,
                temperature=temperature, stream=True,
            )
            for chunk in resp:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta
        except Exception as exc:  # noqa: BLE001
            raise self._wrap(exc) from exc


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        s = get_settings()
        _llm = GroqLLM(s.groq_api_key, s.groq_model)
    return _llm
