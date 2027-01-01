from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import Base, get_engine
from app.routes import auth, exports, health, imports, inbound, jobs, resumes, tailor


def _has_invalid_unicode(value) -> bool:
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return True
    elif isinstance(value, bytes):
        try:
            value.decode("utf-8")
        except UnicodeDecodeError:
            return True
    elif isinstance(value, dict):
        return any(
            _has_invalid_unicode(key) or _has_invalid_unicode(item)
            for key, item in value.items()
        )
    elif isinstance(value, (list, tuple, set)):
        return any(_has_invalid_unicode(item) for item in value)
    return False


async def _validation_error(request: Request, exc: RequestValidationError):
    # Pydantic rejects lone surrogates before the route runs. The default
    # error serializer then tries to encode the same value and raises a 500.
    # Keep this workaround scoped to the new import endpoints; other routes
    # retain the framework's existing validation response.
    if request.url.path.startswith("/api/jobs/import") and _has_invalid_unicode(exc.errors()):
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "reason": "invalid-unicode",
                    "message": "Import data contains invalid Unicode. Save or export it as UTF-8 and try again.",
                }
            },
        )
    return await request_validation_exception_handler(request, exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Idempotent schema creation. Fine at this scale; revisit if migrations
    # ever become real (see ADR-0007).
    import app.models  # noqa: F401  (registers tables on Base)

    from app.db import ensure_schema_upgrades

    Base.metadata.create_all(get_engine())
    ensure_schema_upgrades()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title=settings.app_name, debug=settings.debug, lifespan=lifespan)
    application.add_exception_handler(RequestValidationError, _validation_error)

    # API routes are registered first. With app.frontend() they always take
    # priority over frontend files regardless of registration order.
    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(resumes.router)
    application.include_router(jobs.router)
    application.include_router(exports.router)
    application.include_router(tailor.router)
    application.include_router(imports.router)
    application.include_router(inbound.router)

    # Serve the built frontend (web/dist) from the same function, so the
    # app runs on one domain with no CORS setup. Vercel promotes these files
    # to its CDN at build time. The guard keeps the API runnable before the
    # frontend has ever been built locally.
    dist_dir = Path(__file__).resolve().parent.parent / "web" / "dist"
    if dist_dir.exists():
        if hasattr(application, "frontend"):
            application.frontend("/", directory=str(dist_dir), fallback="index.html")
        else:
            # Older FastAPI without frontend(): plain static mount.
            application.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
