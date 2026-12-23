"""Builds the services from settings and runs the background threads."""
import logging
import threading

import httpx

from . import jobs, store
from .actions import Executor
from .config import Settings
from .crypto import Crypto
from .db import Db
from .ingestion import Ingestor
from .tms.client import TIMEOUT, TmsClient
from .tms.limiter import RateLimiter
from .worker import Poller, Worker

log = logging.getLogger("runtime")


class Services:
    def __init__(self, settings: Settings, *, http: httpx.Client | None = None,
                 limiter: RateLimiter | None = None, sleep=None):
        self.settings = settings
        self.crypto = Crypto(settings.app_secret, settings.encryption_key)
        self.db = Db(settings.database_url)
        self.limiter = limiter or RateLimiter()
        self.http = http or httpx.Client(timeout=TIMEOUT)
        self._client_extra = {"sleep": sleep} if sleep else {}
        self.executor = Executor(self.db, self.crypto, self.client_for)
        self.ingestor = Ingestor(self.db, self.crypto, self.client_for)
        self.worker = Worker(self.db, self.executor,
                             {"register_webhook": self._register_webhook})
        self.poller: Poller | None = None
        self.demo_tenant = None
        self._threads: list[threading.Thread] = []
        self._stopping = threading.Event()

    def client_for(self, tenant_id) -> TmsClient:
        with self.db.tx() as conn:
            row = conn.execute("SELECT tms_key, key_hash FROM tenants WHERE id=%s",
                               (tenant_id,)).fetchone()
        return TmsClient(self.settings.tms_base_url, self.crypto.decrypt(row["tms_key"]),
                         self.limiter, row["key_hash"], self.http, **self._client_extra)

    def webhook_url(self, tenant_id) -> str:
        token = store.webhook_token(self.crypto, tenant_id)
        return f"{self.settings.public_base_url.rstrip('/')}/api/webhooks/tms/{token}"

    def _register_webhook(self, job):
        if not self.settings.public_base_url.startswith("https://"):
            # A local run sharing the database: leave it for the deployed app.
            raise jobs.Requeue(300, free=True, why="no public url here")
        self.client_for(job["tenant_id"]).register_webhook(self.webhook_url(job["tenant_id"]))

    def setup_demo_tenant(self):
        self.demo_tenant = store.ensure_tenant(self.db, self.crypto,
                                               self.settings.demo_tms_api_key)
        if self.settings.public_base_url.startswith("https://"):
            with self.db.tx() as conn:
                url_id = self.crypto.hash("url", self.settings.public_base_url)[:12]
                jobs.enqueue(conn, "register_webhook", f"webhook:{self.demo_tenant}:{url_id}",
                             tenant_id=self.demo_tenant)

    def start(self):
        self._spawn(self.worker.run_forever)
        if self.settings.demo_tms_api_key:
            self._spawn(self._start_polling)

    def _start_polling(self):
        while not self._stopping.is_set():
            try:
                self.setup_demo_tenant()
                break
            except Exception as exc:  # database still waking up
                log.error("demo tenant setup: %s", type(exc).__name__)
                self._stopping.wait(15)
        else:
            return
        self.worker.wake.set()
        self.poller = Poller(self.ingestor, self.demo_tenant,
                             self.settings.poll_interval_seconds)
        self.poller.run_forever()

    def _spawn(self, target):
        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        self._threads.append(thread)

    def stop(self):
        self._stopping.set()
        self.worker.stopping.set()
        self.worker.wake.set()
        if self.poller:
            self.poller.stopping.set()
            self.poller.hint.set()
        for thread in self._threads:
            thread.join(timeout=5)
        self.db.close()
