"""Small Gmail REST client. It has no send method."""

import httpx
from fastapi import Request
from sqlalchemy.orm import Session

from app.config import Settings
from app.integrations.gmail.exceptions import gmail_error
from app.integrations.gmail.normalizer import normalize_message, normalize_thread
from app.integrations.gmail.oauth import access_token
from app.integrations.gmail.schemas import EmailPage

BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


async def api_request(request: Request, db: Session, settings: Settings, method: str, path: str,
                      *, params: dict | None = None, json: dict | None = None) -> dict:
    token = await access_token(request, db, settings)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.request(method, BASE + path, params=params, json=json,
                                            headers={"Authorization": "Bearer " + token})
    except httpx.RequestError as exc:
        raise gmail_error(502, "gmail_network_error", "Gmail is unreachable") from exc
    if response.status_code == 401:
        raise gmail_error(401, "gmail_auth_expired", "Gmail authorization expired; reconnect")
    if response.status_code == 403:
        try:
            error = response.json().get("error", {})
            if not isinstance(error, dict):
                error = {}
            reasons = {item.get("reason") for item in error.get("errors", [])}
            if reasons & {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"} or error.get("status") == "RESOURCE_EXHAUSTED":
                raise gmail_error(429, "gmail_rate_limited", "Gmail rate limit reached; retry later")
        except ValueError:
            pass
        raise gmail_error(403, "gmail_permission_denied", "Gmail permission denied")
    if response.status_code == 404:
        raise gmail_error(404, "gmail_not_found", "Gmail item was not found")
    if response.status_code == 429:
        raise gmail_error(429, "gmail_rate_limited", "Gmail rate limit reached; retry later")
    if response.status_code == 400:
        code = "gmail_invalid_page_token" if params and params.get("pageToken") else "gmail_invalid_query"
        raise gmail_error(422, code, "Invalid Gmail query or page token")
    if response.status_code >= 400:
        raise gmail_error(502, "gmail_api_error", "Gmail request failed")
    try:
        return response.json()
    except ValueError as exc:
        raise gmail_error(502, "gmail_api_error", "Gmail returned invalid JSON") from exc


async def list_messages(request: Request, db: Session, settings: Settings, *, query: str = "",
                        page_token: str | None = None, page_size: int = 20) -> EmailPage:
    params = {"maxResults": page_size}
    if query:
        params["q"] = query
    if page_token:
        params["pageToken"] = page_token
    data = await api_request(request, db, settings, "GET", "/messages", params=params)
    summaries = []
    for item in data.get("messages", []):
        detail = await api_request(request, db, settings, "GET", "/messages/" + item["id"],
                                   params={"format": "metadata"})
        summaries.append(normalize_message(detail))
    return EmailPage(messages=summaries, next_page_token=data.get("nextPageToken"),
                     result_size_estimate=data.get("resultSizeEstimate", 0))


async def get_message(request: Request, db: Session, settings: Settings, message_id: str):
    data = await api_request(request, db, settings, "GET", "/messages/" + message_id, params={"format": "full"})
    return normalize_message(data, include_body=True)


async def get_thread(request: Request, db: Session, settings: Settings, thread_id: str):
    data = await api_request(request, db, settings, "GET", "/threads/" + thread_id, params={"format": "full"})
    return normalize_thread(data)
