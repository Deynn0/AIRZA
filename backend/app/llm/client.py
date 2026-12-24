from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class LLMProviderStatus:
    configured: bool
    provider: Optional[str]
    model: Optional[str]


class LLMClientError(RuntimeError):
    """Raised when an upstream LLM provider call fails."""


def get_llm_status() -> LLMProviderStatus:
    preferred = settings.llm_provider.lower()

    if preferred == "gemini" and settings.gemini_api_key:
        return LLMProviderStatus(True, "gemini", settings.llm_model or "gemini-2.0-flash")
    if preferred == "openai" and settings.openai_api_key:
        return LLMProviderStatus(True, "openai", settings.llm_model or "gpt-4o-mini")
    if preferred == "groq" and settings.groq_api_key:
        return LLMProviderStatus(True, "groq", settings.llm_model or "llama-3.3-70b-versatile")

    # Auto-detect when AIRZA_LLM_PROVIDER is unset
    if settings.gemini_api_key:
        return LLMProviderStatus(True, "gemini", settings.llm_model or "gemini-2.0-flash")
    if settings.openai_api_key:
        return LLMProviderStatus(True, "openai", settings.llm_model or "gpt-4o-mini")
    if settings.groq_api_key:
        return LLMProviderStatus(True, "groq", settings.llm_model or "llama-3.3-70b-versatile")

    return LLMProviderStatus(False, None, None)


async def generate_llm_reply(
    *,
    system_prompt: str,
    user_prompt: str,
    history: list[dict[str, str]] | None = None,
    timeout_seconds: float = 25.0,
) -> tuple[str, str, str]:
    """
    Call the configured LLM provider via REST (httpx).
    Returns (reply_text, provider_name, model_name).
    """
    status = get_llm_status()
    if not status.configured or not status.provider or not status.model:
        raise LLMClientError("No LLM API key is configured.")

    history = history or []
    if status.provider == "gemini":
        text = await _call_gemini(
            api_key=settings.gemini_api_key,
            model=status.model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            history=history,
            timeout_seconds=timeout_seconds,
        )
    elif status.provider == "openai":
        text = await _call_openai_compatible(
            url="https://api.openai.com/v1/chat/completions",
            api_key=settings.openai_api_key,
            model=status.model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            history=history,
            timeout_seconds=timeout_seconds,
        )
    elif status.provider == "groq":
        text = await _call_openai_compatible(
            url="https://api.groq.com/openai/v1/chat/completions",
            api_key=settings.groq_api_key,
            model=status.model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            history=history,
            timeout_seconds=timeout_seconds,
        )
    else:
        raise LLMClientError(f"Unsupported LLM provider: {status.provider}")

    return text.strip(), status.provider, status.model


async def _call_gemini(
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    history: list[dict[str, str]],
    timeout_seconds: float,
) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    contents: list[dict[str, Any]] = []
    for turn in history[-8:]:
        role = "model" if turn.get("role") == "assistant" else "user"
        content = (turn.get("content") or "").strip()
        if content:
            contents.append({"role": role, "parts": [{"text": content}]})
    contents.append({"role": "user", "parts": [{"text": user_prompt}]})

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 700},
    }

    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        resp = await client.post(url, params={"key": api_key}, json=payload)
        if resp.status_code >= 400:
            logger.warning("Gemini API error %s: %s", resp.status_code, resp.text[:300])
            raise LLMClientError(f"Gemini API returned HTTP {resp.status_code}.")
        data = resp.json()

    candidates = data.get("candidates") or []
    if not candidates:
        raise LLMClientError("Gemini returned no candidates.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    if not text:
        raise LLMClientError("Gemini returned an empty response.")
    return text


async def _call_openai_compatible(
    *,
    url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    history: list[dict[str, str]],
    timeout_seconds: float,
) -> str:
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for turn in history[-8:]:
        role = turn.get("role", "user")
        if role not in {"user", "assistant"}:
            role = "user"
        content = (turn.get("content") or "").strip()
        if content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_prompt})

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 700,
    }

    async with httpx.AsyncClient(timeout=timeout_seconds) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code >= 400:
            logger.warning("LLM API error %s: %s", resp.status_code, resp.text[:300])
            raise LLMClientError(f"LLM API returned HTTP {resp.status_code}.")
        data = resp.json()

    choices = data.get("choices") or []
    if not choices:
        raise LLMClientError("LLM API returned no choices.")
    text = ((choices[0].get("message") or {}).get("content") or "").strip()
    if not text:
        raise LLMClientError("LLM API returned an empty response.")
    return text
