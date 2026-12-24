from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.core.logging import get_logger
from app.llm.client import get_llm_status
from app.llm.copilot import run_copilot_chat

logger = get_logger(__name__)

router = APIRouter(
    prefix="/copilot",
    tags=["AIRZA Copilot"],
)


class CopilotHistoryMessage(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=2000)


class CopilotChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    location_name: Optional[str] = Field(None, max_length=160)
    location_id: Optional[int] = Field(None, ge=1)
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    history: list[CopilotHistoryMessage] = Field(default_factory=list)


class CopilotChatResponse(BaseModel):
    success: bool = True
    reply: str
    mode: str
    provider: Optional[str] = None
    model: Optional[str] = None
    tools_used: list[str] = Field(default_factory=list)
    location: Optional[dict[str, Any]] = None
    context_summary: dict[str, Any] = Field(default_factory=dict)
    notices: list[str] = Field(default_factory=list)
    suggested_followups: list[str] = Field(default_factory=list)


class CopilotStatusResponse(BaseModel):
    enabled: bool = True
    mode: str
    llm_configured: bool
    provider: Optional[str] = None
    model: Optional[str] = None


@router.get(
    "/status",
    response_model=CopilotStatusResponse,
    summary="Check AIRZA Copilot status and LLM provider configuration",
)
async def get_copilot_status() -> CopilotStatusResponse:
    llm = get_llm_status()
    return CopilotStatusResponse(
        enabled=True,
        mode="llm" if llm.configured else "data_grounded",
        llm_configured=llm.configured,
        provider=llm.provider,
        model=llm.model,
    )


@router.post(
    "/chat",
    response_model=CopilotChatResponse,
    summary="Ask AIRZA Copilot a location-aware air-quality question",
)
async def copilot_chat(payload: CopilotChatRequest) -> CopilotChatResponse:
    try:
        result = await run_copilot_chat(
            message=payload.message,
            location_name=payload.location_name,
            latitude=payload.latitude,
            longitude=payload.longitude,
            location_id=payload.location_id,
            history=[item.model_dump() for item in payload.history],
        )
        return CopilotChatResponse(success=True, **result)
    except Exception as exc:
        logger.exception("Copilot chat failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process Copilot request right now.",
        )
