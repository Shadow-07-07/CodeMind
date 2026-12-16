import logging
from collections import deque
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from app.config import get_settings
from app.services.accounts import current_identity, identify

logger = logging.getLogger("codemind.http")


class WorkspaceGuard:
    """Authorize before multipart parsing and bound total work per API process."""

    def __init__(self, app):
        self.app = app
        self.lock = Lock()
        self.requests = deque()
        self.active = 0

    def admit(self):
        now = monotonic()
        with self.lock:
            while self.requests and self.requests[0] <= now - 60:
                self.requests.popleft()
            if self.active >= 4 or len(self.requests) >= 60:
                return False
            self.requests.append(now)
            self.active += 1
            return True

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        settings = get_settings()
        headers = Headers(scope=scope)
        path = scope["path"].rstrip("/")
        write = scope["method"] not in {"GET", "HEAD", "OPTIONS"}
        request_id = uuid4().hex
        started = monotonic()
        status = None
        admitted = False

        async def respond(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                out = MutableHeaders(scope=message)
                out["X-Request-ID"] = request_id
                out["X-Content-Type-Options"] = "nosniff"
                out["Cache-Control"] = "no-store"
            await send(message)

        async def reject(code, detail, extra=None):
            await JSONResponse({"detail": detail}, status_code=code, headers=extra)(
                scope, receive, respond
            )

        limit = (
            (settings.max_upload_size_mb * 1024 + 64) * 1024
            if path == "/upload"
            else 256 * 1024
        )
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, "Request body too large.")
            return message

        identity_scope = current_identity.set(None)
        try:
            if write or path == "/workspace" or path.startswith("/auth/"):
                public_login = write and path in {
                    "/auth/login",
                    "/auth/accept",
                    "/auth/register",
                    "/auth/google",
                }
                if not public_login:
                    auth = headers.get("authorization", "")
                    bearer = auth[7:] if auth.startswith("Bearer ") else ""
                    identity = await run_in_threadpool(identify, bearer)
                    if not identity:
                        return await reject(
                            401,
                            "Enter a valid workspace token.",
                            {
                                "WWW-Authenticate": "Bearer",
                                "X-Access-Mode": settings.access_mode,
                                "X-Google-Client-ID": settings.google_client_id
                                if settings.access_mode == "self_service"
                                else "",
                            },
                        )
                    current_identity.set(identity)
                    if (
                        identity.personal
                        and not identity.has_key
                        and path in {"/upload", "/query"}
                    ):
                        return await reject(
                            403, "Add your Gemini API key in workspace settings first."
                        )
                if write:
                    origin = headers.get("origin")
                    allowed = settings.parsed_cors_origins
                    if (
                        not settings.workspace_token
                        and origin
                        and origin not in allowed
                        and "*" not in allowed
                    ):
                        if origin != f"{scope['scheme']}://{headers.get('host')}":
                            return await reject(403, "Origin not allowed.")
                    length = headers.get("content-length", "0")
                    if (
                        not length.isdecimal()
                        or len(length) > 12
                        or int(length) > limit
                    ):
                        return await reject(413, "Request body too large.")
                    admitted = self.admit()
                    if not admitted:
                        return await reject(
                            429,
                            "Workspace busy. Try again shortly.",
                            {"Retry-After": "15"},
                        )
            await self.app(scope, limited_receive, respond)
        except Exception as exc:
            logger.error("request_id=%s error=%s", request_id, type(exc).__name__)
            if status is not None:
                raise
            await reject(
                500, "Internal service error. Contact the operator with the request ID."
            )
        finally:
            current_identity.reset(identity_scope)
            if admitted:
                with self.lock:
                    self.active -= 1
            if write:
                logger.info(
                    "request_id=%s status=%s elapsed_ms=%d",
                    request_id,
                    status,
                    (monotonic() - started) * 1000,
                )
