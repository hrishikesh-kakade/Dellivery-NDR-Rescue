import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api, console, store
from .config import Settings
from .db import ping
from .runtime import Services

log = logging.getLogger("app")


class RedactWebhookToken(logging.Filter):
    """The webhook URL is a secret; keep it out of the access log."""

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(
                re.sub(r"(/api/webhooks/tms/)[^\s?]+", r"\1***", a) if isinstance(a, str) else a
                for a in record.args)
        return True


def _configure_logging():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactWebhookToken) for f in access.filters):
        access.addFilter(RedactWebhookToken())


def _build(settings: Settings) -> Services | None:
    """None (health still served) when the database or secrets are not configured."""
    if not (settings.database_url and settings.app_secret and settings.encryption_key):
        log.warning("DATABASE_URL, APP_SECRET or ENCRYPTION_KEY missing: agent not started")
        return None
    try:
        return Services(settings)
    except ValueError:
        log.error("APP_SECRET or ENCRYPTION_KEY is malformed: agent not started")
        return None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        _configure_logging()
        app.state.services = services = _build(settings)
        if services:
            try:
                services.load_model()
            except Exception as exc:  # database still waking up; retried by the poller thread
                log.warning("saved model not loaded: %s", type(exc).__name__)
        if services and settings.worker_enabled:
            services.start()
        yield
        if services:
            services.stop()

    app = FastAPI(title="Dellivery NDR agent", lifespan=lifespan)
    app.state.services = None
    app.include_router(api.router)
    app.include_router(console.router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        ok = ping(settings.database_url)
        return JSONResponse({"database": "ok" if ok else "unavailable"}, 200 if ok else 503)

    @app.post("/api/webhooks/tms/{token}", status_code=202)
    def tms_webhook(token: str):
        """Unsigned and of unknown shape, so it is only a hint: the body is never read."""
        services = app.state.services
        if services is None:
            return JSONResponse({"error": "not configured"}, 503)
        tenant_id = store.tenant_for_webhook(services.db, services.crypto, token)
        if tenant_id is None:
            return JSONResponse({"error": "not found"}, 404)
        if services.poller and tenant_id == services.demo_tenant:
            services.poller.hint.set()
        return {"status": "accepted"}

    # Mounted last so the API routes above win.
    if settings.static_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="ui")
    return app


app = create_app()
