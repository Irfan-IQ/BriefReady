import logging
from time import perf_counter

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.exc import OperationalError

from app.config import get_settings
from app.analysis.gemini_provider import GeminiProvider
from app.analysis.gemini_manager import GeminiServiceUnavailable
from app.analysis.pipeline import analyze
from app.analysis.questions import build_clarification_message
from app.db import DatabaseUnavailable
from app.dependencies import get_analysis_provider
from app.dependencies import get_gemini_manager
from app.rate_limit import analyze_limiter
from app.engines.action_brief import generate_action_brief
from app.engines.clarifications import rank_clarifications
from app.engines.contracts import (
    ActionBriefInput, ActionBriefResult,
    ClarificationRankingInput, ClarificationRankingResult,
    TechnologyRecommendationInput, TechnologyRecommendationResult,
)
from app.engines.technology import rank_candidates
from app.routes.auth import router as auth_router
from app.routes.clarification_form import router as clarification_form_router
from app.routes.project_versions import router as project_versions_router
from app.routes.platform import router as platform_router
from app.routes.conversion import get_conversion_service, router as conversion_router
from app.integrations.gmail.router import router as gmail_router
from app.schemas import AnalysisResponse, ClarificationQuestion, ClientInput
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("briefready.api")
app = FastAPI(title="BriefReady API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(platform_router)
app.include_router(gmail_router)
app.include_router(clarification_form_router)
app.include_router(project_versions_router)
app.include_router(conversion_router)


class _ConversionBodyTooLarge(Exception):
    pass


class _ClarificationBodyTooLarge(Exception):
    pass


class _ProjectVersionBodyTooLarge(Exception):
    pass


@app.middleware("http")
async def limit_conversion_request_body(request: Request, call_next):
    """Bound conversion request bytes before Starlette parses multipart/JSON."""
    if not request.url.path.startswith("/api/v1/inputs/"):
        return await call_next(request)
    settings = get_settings()
    content_type = request.headers.get("content-type", "").lower()
    limit = settings.conversion_max_file_bytes + 2 * 1024 * 1024 if "multipart/" in content_type else settings.conversion_max_text_bytes + 64 * 1024
    declared_length = request.headers.get("content-length")
    if declared_length:
        try:
            if int(declared_length) > limit:
                return JSONResponse(status_code=413, content={"error": {"code": "file_too_large", "message": "Conversion request body exceeds the configured limit"}})
        except ValueError:
            return JSONResponse(status_code=400, content={"error": {"code": "invalid_request", "message": "Invalid Content-Length header"}})
    received = 0
    original_receive = request._receive

    async def limited_receive():
        nonlocal received
        message = await original_receive()
        if message.get("type") == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise _ConversionBodyTooLarge
        return message

    request._receive = limited_receive
    try:
        return await call_next(request)
    except _ConversionBodyTooLarge:
        return JSONResponse(status_code=413, content={"error": {"code": "file_too_large", "message": "Conversion request body exceeds the configured limit"}})


@app.middleware("http")
async def limit_clarification_request_body(request: Request, call_next):
    if not request.url.path.startswith("/api/v1/clarification-form") or request.method not in {"POST", "PATCH", "PUT"}:
        return await call_next(request)
    limit = get_settings().clarification_request_max_bytes
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > limit:
                return JSONResponse(status_code=413, content={"error": {"code": "request_too_large", "message": "Clarification form request exceeds the configured limit"}})
        except ValueError:
            return JSONResponse(status_code=400, content={"error": {"code": "invalid_request", "message": "Invalid Content-Length header"}})
    received = 0
    original_receive = request._receive

    async def limited_receive():
        nonlocal received
        message = await original_receive()
        if message.get("type") == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise _ClarificationBodyTooLarge
        return message

    request._receive = limited_receive
    try:
        return await call_next(request)
    except _ClarificationBodyTooLarge:
        return JSONResponse(status_code=413, content={"error": {"code": "request_too_large", "message": "Clarification form request exceeds the configured limit"}})


@app.middleware("http")
async def limit_project_version_request_body(request: Request, call_next):
    if (not request.url.path.startswith("/api/v1/projects/") or
            not (request.url.path.endswith("/versions") or request.url.path.endswith("/versions/compare")) or
            request.method != "POST"):
        return await call_next(request)
    limit = 8 * 1024 if request.url.path.endswith("/versions/compare") else 512 * 1024 + 64 * 1024
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > limit:
                return JSONResponse(status_code=413, content={"error": {"code": "request_too_large", "message": "Project version request exceeds the configured limit"}})
        except ValueError:
            return JSONResponse(status_code=400, content={"error": {"code": "invalid_request", "message": "Invalid Content-Length header"}})
    received = 0
    original_receive = request._receive

    async def limited_receive():
        nonlocal received
        message = await original_receive()
        if message.get("type") == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise _ProjectVersionBodyTooLarge
        return message

    request._receive = limited_receive
    try:
        return await call_next(request)
    except _ProjectVersionBodyTooLarge:
        return JSONResponse(status_code=413, content={"error": {"code": "request_too_large", "message": "Project version request exceeds the configured limit"}})


@app.on_event("startup")
async def initialize_gemini_manager() -> None:
    """Discover credentials early without making a provider/network request."""
    settings = get_settings()
    if settings.analysis_provider == "gemini" and not settings.gemini_mock_mode:
        get_gemini_manager(tuple(settings.gemini_api_keys()))
        try:
            import spacy
            spacy.load("en_core_web_sm")
        except (ImportError, OSError) as exc:
            logger.error("[startup] en_core_web_sm is required in non-mock mode but is unavailable: %s", exc)
            raise RuntimeError("en_core_web_sm is required; install `en-core-web-sm` from requirements.txt") from exc


@app.on_event("shutdown")
async def shutdown_conversion_service() -> None:
    """Release bounded conversion workers during process shutdown."""
    get_conversion_service().shutdown(wait=True)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    started = perf_counter()
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/v1/clarification-form/"):
        parts = path.split("/")
        if len(parts) >= 5 and parts[4] not in {"manage", "projects"}:
            parts[4] = "[REDACTED_FORM_TOKEN]"
        path = "/".join(parts)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
    logger.info("%s %s %s %.1fms", request.method, path, response.status_code, (perf_counter() - started) * 1000)
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = [{"field": ".".join(str(part) for part in error["loc"]), "message": error["msg"]} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"error": {"code": "validation_error", "message": "Invalid request", "details": details}})


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
    codes = {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        413: "request_too_large",
        422: "validation_error",
        429: "rate_limited",
        503: "service_unavailable",
    }
    detail = exc.detail
    if isinstance(detail, dict) and {"code", "message"}.issubset(detail):
        return JSONResponse(status_code=exc.status_code, content={"error": detail})
    return JSONResponse(status_code=exc.status_code, content={"error": {"code": codes.get(exc.status_code, "http_error"), "message": str(detail)}})


@app.exception_handler(DatabaseUnavailable)
async def database_unavailable(_: Request, exc: DatabaseUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"error": {"code": "service_unavailable", "message": str(exc)}})


@app.exception_handler(GeminiServiceUnavailable)
async def gemini_unavailable(_: Request, exc: GeminiServiceUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"error": {"code": "gemini_unavailable", "category": exc.category,
                                                               "message": str(exc)}})


@app.exception_handler(OperationalError)
async def database_connection_error(_: Request, exc: OperationalError) -> JSONResponse:
    logger.exception("Database connection failed", exc_info=exc)
    return JSONResponse(status_code=503, content={"error": {"code": "service_unavailable", "message": "Database unavailable"}})


def _scrub_secrets(text: str) -> str:
    """Redact API-key shaped substrings before logging or returning them.

    Defence-in-depth for any error path that stringifies an exception payload:
    the manager never returns the key, but a third-party client may surface it
    in a repr or a message. Server logs stay useful (prefix preserved) while
    the full secret is not written.
    """
    import re
    settings = get_settings()
    scrubbed = text
    for _, value in settings.gemini_api_keys():
        if value and value in scrubbed:
            scrubbed = scrubbed.replace(value, f"{value[:4]}***REDACTED***")
    scrubbed = re.sub(r"AIza[0-9A-Za-z_\-]{30,}", "AIza***REDACTED***", scrubbed)
    return scrubbed


@app.exception_handler(Exception)
async def unexpected_error(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled request error: %s", _scrub_secrets(str(exc)))
    return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": "Internal server error"}})


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/ready")
def ready():
    """Report deployable dependencies without exposing credentials or model paths."""
    from pathlib import Path
    from sqlalchemy import text
    from app.db import get_engine

    settings = get_settings()
    checks = {"provider": settings.analysis_provider == "mock" or bool(settings.gemini_api_keys())}
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:
        checks["database"] = False
    root = Path(settings.semantic_model_root)
    checks["semantic"] = all((root / name / "model.onnx").is_file() and
                             (root / name / "tokenizer.json").is_file() for name in ("embedding", "nli"))
    required = checks["provider"] and checks["database"] and (settings.semantic_mode != "required" or checks["semantic"])
    return JSONResponse(status_code=200 if required else 503,
                        content={"status": "ready" if required else "not_ready", "checks": checks,
                                 "semantic_mode": settings.semantic_mode})


class StatelessAnalysisRequest(BaseModel):
    input: ClientInput
    project_context: str = Field(default="", max_length=25000)


def _rate_limit_identity(request: Request) -> str:
    session_cookie = request.cookies.get(get_settings().session_cookie_name, "")
    if session_cookie:
        return f"sess:{session_cookie[:16]}"
    return f"ip:{request.client.host if request.client else 'unknown'}"


@app.post("/api/v1/analyze", response_model=AnalysisResponse)
async def analyze_request(request: Request, client_input: ClientInput | StatelessAnalysisRequest, provider: GeminiProvider = Depends(get_analysis_provider)) -> AnalysisResponse:
    if not analyze_limiter().check_and_consume(_rate_limit_identity(request)):
        raise HTTPException(status_code=429, detail="Too many analysis requests; try again shortly")
    context = ""
    if isinstance(client_input, StatelessAnalysisRequest):
        context = client_input.project_context
        client_input = client_input.input
    if not client_input.text.strip():
        raise HTTPException(status_code=422, detail="Client request cannot be blank")
    return await analyze(client_input, provider, context)


@app.post("/api/v1/analyze/stream")
async def analyze_stream(request: Request, client_input: ClientInput | StatelessAnalysisRequest,
                         provider: GeminiProvider = Depends(get_analysis_provider)):
    """Emit ordered pipeline stages and a final result, retaining the old result frame."""
    import asyncio
    import json as _json
    if not analyze_limiter().check_and_consume(_rate_limit_identity(request)):
        raise HTTPException(status_code=429, detail="Too many analysis requests; try again shortly")
    context = ""
    if isinstance(client_input, StatelessAnalysisRequest):
        context = client_input.project_context
        client_input = client_input.input
    if not client_input.text.strip():
        raise HTTPException(status_code=422, detail="Client request cannot be blank")

    async def events():
        queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()
        def progress(stage: str, data: dict) -> None:
            queue.put_nowait((stage, data))
        task = asyncio.create_task(analyze(client_input, provider, context, progress=progress))
        try:
            while not task.done() or not queue.empty():
                try:
                    stage, data = await asyncio.wait_for(queue.get(), 0.25)
                except TimeoutError:
                    continue
                yield f"event: {stage}\ndata: {_json.dumps(data)}\n\n"
            result = await task
            yield f"event: {'analysis_degraded' if result.analysis_status == 'degraded' else 'analysis_completed'}\ndata: {_json.dumps({'status': result.analysis_status})}\n\n"
            yield f"event: result\ndata: {result.model_dump_json()}\n\n"
            yield "event: done\ndata: {}\n\n"
        except GeminiServiceUnavailable as exc:
            failure = _json.dumps({'code': 'gemini_unavailable', 'category': exc.category, 'message': str(exc)})
            yield f"event: analysis_failed\ndata: {failure}\n\n"
            yield f"event: error\ndata: {failure}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(events(), media_type="text/event-stream")


class ClarificationMessageRequest(BaseModel):
    questions: list[ClarificationQuestion]


class ClarificationMessageResponse(BaseModel):
    message: str


@app.post("/api/v1/clarifications/message", response_model=ClarificationMessageResponse)
def clarification_message(payload: ClarificationMessageRequest) -> ClarificationMessageResponse:
    return ClarificationMessageResponse(message=build_clarification_message(payload.questions))


@app.post("/api/v1/clarifications/rank", response_model=ClarificationRankingResult)
def clarification_rank(payload: ClarificationRankingInput) -> ClarificationRankingResult:
    return rank_clarifications(payload)


@app.post("/api/v1/action-brief", response_model=ActionBriefResult)
def action_brief(payload: ActionBriefInput) -> ActionBriefResult:
    return generate_action_brief(payload)


@app.post("/api/v1/technology/rank", response_model=TechnologyRecommendationResult)
def technology_rank(payload: TechnologyRecommendationInput) -> TechnologyRecommendationResult:
    return rank_candidates(payload)


class FocusedClarificationRequest(BaseModel):
    original_text: str = Field(min_length=1)
    answered_questions: list[dict[str, str]] = Field(default_factory=list, description="[{question_id, question, answer}]")
    project_context: str = Field(default="", max_length=25000)
    project_type: str = "unknown"


@app.post("/api/v1/analyze/clarified", response_model=AnalysisResponse)
async def analyze_with_clarifications(
    payload: FocusedClarificationRequest,
    provider: GeminiProvider = Depends(get_analysis_provider),
) -> AnalysisResponse:
    """Re-run the pipeline with answered clarifications folded into the source.

    Cheaper than a full re-prompt that rebuilds project context from scratch:
    the answers are appended to the original text with a clear separator so
    the LLM upgrades the affected requirements without re-litigating settled
    scope.
    """
    if not payload.answered_questions:
        raise HTTPException(status_code=422, detail="At least one answered question is required")
    addendum_lines = ["", "--- Client clarifications ---"]
    for entry in payload.answered_questions:
        q = entry.get("question", "").strip()
        a = entry.get("answer", "").strip()
        if q and a:
            addendum_lines.append(f"Q: {q}")
            addendum_lines.append(f"A: {a}")
    combined = payload.original_text.rstrip() + "\n" + "\n".join(addendum_lines) + "\n"
    project_type = payload.project_type if payload.project_type in {"software", "hardware", "other", "unknown"} else "unknown"
    client_input = ClientInput(text=combined, project_type=project_type)
    return await analyze(client_input, provider, payload.project_context)
