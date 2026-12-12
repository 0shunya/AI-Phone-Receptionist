"""FastAPI application factory."""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import voice
from app.api.errors import install_error_handlers
from app.api.routes import router
from app.auth import bearer_user
from app.config import get_settings
from app.logging_config import configure_logging

log = logging.getLogger("app")
OPEN_PATHS = {"/api/health", "/api/auth/google", "/", "/docs", "/openapi.json"}


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(json_logs=settings.app_env == "production")
    if settings.app_env == "production" and any("localhost" in o for o in settings.cors_origins):
        log.warning("FRONTEND_ORIGIN contains localhost in production")
    if settings.agent_brain == "gemini" and not settings.gemini_configured:
        log.warning("GEMINI_API_KEY is not set: every call will be handed to a human (reason model_unavailable)")

    app = FastAPI(title="AI Phone Receptionist API", version=__version__,
                  docs_url="/docs" if settings.app_env != "production" else None)
    install_error_handlers(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        started = time.perf_counter()
        if (settings.google_client_id and request.method != "OPTIONS" and request.url.path.startswith("/api")
                and request.url.path not in OPEN_PATHS):
            user = bearer_user(request.headers.get("authorization"))
            if user is None:
                return JSONResponse({"error": {"code": "sign_in_required",
                                               "message": "Sign in with Google to use this deployment.",
                                               "details": None}}, status_code=401,
                                    headers={"X-Request-Id": request_id})
            request.state.user = user
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        if request.url.path != "/api/health":
            log.info("request", extra={"request_id": request_id, "method": request.method, "path": request.url.path,
                                       "status": response.status_code,
                                       "duration_ms": round((time.perf_counter() - started) * 1000)})
        return response

    # Added last so it is the OUTERMOST layer. Otherwise responses that request_context returns itself (the 401
    # sign-in gate) carry no Access-Control-Allow-Origin, and a cross-origin browser sees only a network error,
    # so the sign-in screen never appears. This bit the Expense Scanner in production.
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH"],
                       allow_headers=["Content-Type", "Idempotency-Key", "Authorization", "X-Request-Id"],
                       expose_headers=["X-Request-Id"], max_age=600)

    app.include_router(router)
    app.include_router(voice.router)

    @app.get("/")
    def root():
        return {"service": "ai-phone-receptionist", "version": __version__, "health": "/api/health"}

    return app


app = create_app()
