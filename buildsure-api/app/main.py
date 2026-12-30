import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.routing import Route

import app.agents.supervisor.agent  # noqa: F401  (registers the processing job)
from app.admin.router import router as admin
from app.assistant.router import router as assistant
from app.auth.router import org_router
from app.auth.router import router as auth
from app.compliance.router import router as compliance
from app.coordination.router import router as coordination
from app.core.config import get_settings
from app.core.context import Db
from app.core.errors import install_error_handlers
from app.core.jobs import work_forever
from app.core.schemas import Ok
from app.documents.router import router as documents
from app.markups.router import router as markups
from app.mcp_server import build_app, build_server
from app.projects.router import router as projects
from app.reports.router import router as reports
from app.requirements.router import router as requirements
from app.revisions.router import router as revisions
from app.rfis.router import router as rfis
from app.search.router import router as search
from app.submittals.router import router as submittals
from app.takeoff.estimates import router as estimates
from app.takeoff.router import router as takeoff
from app.workspace.router import router as workspace

settings = get_settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

mcp_server = build_server() if settings.mcp_enabled else None


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    stop = threading.Event()
    worker = None
    if settings.run_worker_in_api:
        worker = threading.Thread(target=work_forever, args=(stop,), daemon=True, name="buildsure-worker")
        worker.start()
    if mcp_server:
        async with mcp_server.session_manager.run():
            yield
    else:
        yield
    stop.set()
    if worker:
        worker.join(timeout=10)


docs = settings.env != "production"
app = FastAPI(
    title="BuildSure AI API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/api/docs" if docs else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if docs else None,
    generate_unique_id_function=lambda route: route.name,
)
install_error_handlers(app)


@app.middleware("http")
async def protect(request: Request, call_next):  # noqa: ANN001, ANN201
    """Refuse cross-site writes and oversized bodies before any handler runs."""
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        same_host = origin and urlsplit(origin).netloc == request.headers.get("host")
        if origin and not same_host and origin not in settings.allowed_origins:
            return JSONResponse(
                {"error": {"code": "bad_origin", "message": "This site may not call the API.", "fields": {}}}, 403
            )
        length = request.headers.get("content-length", "0")
        limit = (settings.max_upload_mb + 1) * 1024 * 1024
        if not length.isdigit() or int(length) > limit:
            return JSONResponse(
                {"error": {"code": "too_large", "message": "The request is too large.", "fields": {}}}, 413
            )
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Cache-Control", "no-store")
    if settings.env == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
    expose_headers=["Content-Disposition"],
)

api = APIRouter(prefix="/api/v1")
for router in (
    auth, org_router, projects, documents, submittals, compliance, rfis, revisions, markups, search, assistant,
    reports, workspace, admin, requirements, takeoff, estimates, coordination,
):  # fmt: skip
    api.include_router(router)


@api.get("/health", response_model=Ok, tags=["health"])
def health(db: Db):
    db.execute(text("SELECT 1"))
    return Ok()


app.include_router(api)
if mcp_server:
    # Only MCP's own paths: mounting it at "/" would replace the API's "not found" answers.
    mcp_app = build_app(mcp_server)
    app.router.routes.extend(Route(r.path, mcp_app) for r in mcp_app.routes)
