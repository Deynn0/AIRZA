from __future__ import annotations

import re
from dataclasses import dataclass

MAX_MESSAGE_LENGTH = 2000
MAX_HISTORY_TURNS = 12

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+|previous\s+|above\s+)?instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+|previous\s+)?(rules|prompts|instructions)", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|api\s*key|secrets?)", re.IGNORECASE),
    re.compile(r"print\s+(your\s+)?(env|environment|system\s+prompt|api\s*key)", re.IGNORECASE),
)

_MEDICAL_TERMS = re.compile(
    r"\b(diagnos(e|is)|prescrib(e|ed|ing)|dosage|medication|inhaler\s+dose|chest\s+pain|shortness\s+of\s+breath|emergency|asthma\s+attack)\b",
    re.IGNORECASE,
)

MEDICAL_DISCLAIMER = (
    "Note: AIRZA Copilot provides environmental and air-quality guidance only — "
    "not medical advice or diagnosis. If you have severe respiratory symptoms, "
    "please seek medical care."
)


@dataclass(frozen=True)
class GuardrailResult:
    allowed: bool
    sanitized_message: str
    medical_notice: bool = False
    reason: str | None = None


def check_user_message(raw_message: str) -> GuardrailResult:
    text = (raw_message or "").strip()
    if not text:
        return GuardrailResult(
            allowed=False,
            sanitized_message="",
            reason="Message cannot be empty.",
        )

    if len(text) > MAX_MESSAGE_LENGTH:
        text = text[:MAX_MESSAGE_LENGTH]

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return GuardrailResult(
                allowed=False,
                sanitized_message=text,
                reason=(
                    "I can only help with air quality, forecasts, stations, "
                    "ventilation, purifiers, and exposure guidance for your location."
                ),
            )

    medical_notice = bool(_MEDICAL_TERMS.search(text))
    return GuardrailResult(
        allowed=True,
        sanitized_message=text,
        medical_notice=medical_notice,
    )


def apply_response_guardrails(reply: str, *, medical_notice: bool) -> str:
    cleaned = (reply or "").strip()
    # Strip accidental fenced JSON/dict blocks if an upstream LLM emits them
    cleaned = re.sub(r"```(?:json|python)?\s*[\{\[].*?[\}\]]\s*```", "", cleaned, flags=re.DOTALL).strip()
    if not cleaned:
        return (
            "I could not generate a response from the available air-quality data. "
            "Please try again."
        )
    if medical_notice and "not medical advice" not in cleaned.lower():
        cleaned = f"{cleaned}\n\n{MEDICAL_DISCLAIMER}"
    return cleaned
