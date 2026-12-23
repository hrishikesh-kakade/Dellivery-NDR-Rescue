"""Two background threads: one runs jobs, one polls the TMS for the demo tenant.

Neither queries the database in a tight loop, so a free-tier database can sleep.
"""
import logging
import threading
import time

from . import jobs

log = logging.getLogger("worker")
HINT_MIN_GAP = 20


class Worker:
    def __init__(self, db, executor, extra_handlers: dict | None = None):
        self.db, self.executor = db, executor
        self.handlers = {"run_action": executor.run_action,
                         "reconcile_action": executor.reconcile_action,
                         **(extra_handlers or {})}
        self.wake = threading.Event()
        self.stopping = threading.Event()

    def run_once(self) -> bool:
        job = jobs.claim(self.db)
        if job is None:
            return False
        try:
            if job["attempts"] > jobs.MAX_ATTEMPTS:  # kept crashing mid-job
                self._give_up(job)
            else:
                self.handlers[job["type"]](job)
                jobs.finish(self.db, job)
        except jobs.Requeue as again:
            self._later(job, again)
        except Exception as exc:  # LeaseLost included: the fenced updates below become no-ops
            # The type only: a message could quote customer data.
            log.error("job %s (%s) case %s failed: %s", job["id"], job["type"], job["case_id"],
                      type(exc).__name__)
            self._later(job, jobs.Requeue(why=type(exc).__name__))
        return True

    def _later(self, job, again: jobs.Requeue):
        if not again.free and job["attempts"] >= jobs.MAX_ATTEMPTS:
            self._give_up(job)
        else:
            delay = jobs.backoff(job["attempts"]) if again.delay is None else again.delay
            jobs.requeue(self.db, job, delay, again.free, again.why)

    def _give_up(self, job):
        if job["action_id"] is not None:
            self.executor.give_up(job)
        else:
            jobs.finish(self.db, job, "dead", "attempts exhausted")

    def run_forever(self):
        while not self.stopping.is_set():
            try:
                self.wake.clear()
                while self.run_once() and not self.stopping.is_set():
                    pass
                due = jobs.seconds_until_due(self.db)
                self.wake.wait(3600 if due is None else min(max(due, 0.5), 3600))
            except Exception as exc:
                log.error("worker loop: %s", type(exc).__name__)
                self.stopping.wait(30)


class Poller:
    def __init__(self, ingestor, tenant_id, interval: int):
        self.ingestor, self.tenant_id, self.interval = ingestor, tenant_id, interval
        self.hint = threading.Event()
        self.stopping = threading.Event()

    def run_forever(self):
        next_full = 0.0
        while not self.stopping.is_set():
            try:
                if time.monotonic() >= next_full:
                    next_full = time.monotonic() + self.interval
                    log.info("full poll: %d new cases", self.ingestor.poll_all(self.tenant_id))
                elif self.hint.is_set():
                    self.hint.clear()
                    log.info("hint poll: %d new cases",
                             self.ingestor.poll_recent(self.tenant_id))
                    self.stopping.wait(HINT_MIN_GAP)  # many webhooks, one poll
            except Exception as exc:
                log.error("poll failed: %s", type(exc).__name__)
                self.stopping.wait(30)
            self.hint.wait(max(next_full - time.monotonic(), 0))
