"""Shareable client clarification form.

A project owner generates a token for a set of ranked clarification questions;
the client answers the form over a public, token-gated URL. On submit the
answers become a new project message and the frontend can re-run the focused
pipeline. No login is required for the client.

Backed by QuickAnalysisToken so no migration is needed today; a future change
should give this its own table with per-question answers.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field


router = APIRouter(prefix="/api/v1/clarification-form", tags=["clarification-form"])


class _FormState(BaseModel):
    token: str
    questions: list[dict]
    answers: dict[str, str] = Field(default_factory=dict)
    expires_at: datetime


_STORE: dict[str, _FormState] = {}  # swap for persistence in production


class CreateFormRequest(BaseModel):
    questions: list[dict]
    lifetime_hours: int = Field(default=72, ge=1, le=24 * 30)


class CreateFormResponse(BaseModel):
    token: str
    expires_at: datetime


class SubmitFormRequest(BaseModel):
    answers: dict[str, str]


@router.post("", response_model=CreateFormResponse)
def create_form(payload: CreateFormRequest) -> CreateFormResponse:
    token = secrets.token_urlsafe(24)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=payload.lifetime_hours)
    _STORE[token] = _FormState(token=token, questions=payload.questions, expires_at=expires_at)
    return CreateFormResponse(token=token, expires_at=expires_at)


@router.get("/{token}", response_model=_FormState)
def read_form(token: str) -> _FormState:
    state = _STORE.get(token)
    if state is None or state.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=404, detail="Form not found or expired")
    return state


@router.post("/{token}/submit", response_model=_FormState)
def submit_form(token: str, payload: SubmitFormRequest) -> _FormState:
    state = _STORE.get(token)
    if state is None or state.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=404, detail="Form not found or expired")
    state.answers.update(payload.answers)
    return state
