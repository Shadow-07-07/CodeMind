import logging
import sqlite3

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR, get_settings
from app.middleware import WorkspaceGuard
from app.routes import auth, query, upload
from app.services.accounts import accounts
from app.services.retriever import workspace_summary
from app.utils.errors import ServiceError

settings = get_settings()
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
)
app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    docs_url=None if settings.app_env == "production" else "/docs",
    redoc_url=None,
)
app.add_middleware(WorkspaceGuard)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.parsed_cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "X-Workspace-Revision"],
    expose_headers=[
        "X-Request-ID",
        "Retry-After",
        "X-Access-Mode",
        "X-Google-Client-ID",
    ],
)


@app.exception_handler(ServiceError)
async def handle_service_error(request, exc):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def handle_validation(request, exc):
    return JSONResponse(
        {"detail": "Invalid request. Check the fields and length limits."},
        status_code=422,
    )


@app.exception_handler(sqlite3.Error)
async def handle_storage_error(request, exc):
    logging.getLogger("codemind").error("Storage error: %s", type(exc).__name__)
    return JSONResponse({"detail": "Workspace storage unavailable."}, status_code=503)


app.include_router(auth.router)
app.include_router(upload.router)
app.include_router(query.router)


@app.get("/health")
def health_check():
    configured = bool(settings.google_genai_api_key)
    return {
        "status": "ok"
        if configured or settings.access_mode == "self_service"
        else "degraded",
        "service": settings.app_name,
        "llm_configured": configured,
        "auth_required": settings.access_mode != "shared"
        or bool(settings.workspace_token),
    }


@app.get("/ready")
def readiness():
    summary = workspace_summary(probe=True)
    if settings.access_mode != "shared":
        with accounts() as db:
            db.execute("SELECT 1 FROM members LIMIT 1").fetchone()
    ready = settings.access_mode == "self_service" or (
        summary["configured"] and summary["compatible"]
    )
    return JSONResponse({"ready": ready}, status_code=200 if ready else 503)


@app.get("/workspace")
def workspace():
    return workspace_summary()


frontend_dist = BASE_DIR.parent / "frontend" / "dist"
if (frontend_dist / "index.html").is_file():
    app.mount(
        "/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend"
    )
