"""Background jobs with persisted state.

`JobRunner` is the seam: the in-process version below suits one machine, and a queue-backed
version (SQS, Celery, Temporal) only needs the same two methods.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Protocol

from erasureproof.storage.database import Database
from erasureproof.storage.repository import now

logger = logging.getLogger(__name__)

Progress = Callable[[float, str], None]
Work = Callable[[Progress], None]


class JobRunner(Protocol):
    def submit(self, kind: str, work: Work) -> str: ...

    def get(self, job_id: str) -> dict[str, Any]: ...


class InProcessRunner:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="job")
        self._futures: dict[str, Future[None]] = {}
        # Anything still marked running belonged to a process that has since stopped.
        # Plan steps are idempotent, so the person can simply run the plan again.
        db.execute(
            "UPDATE jobs SET status='interrupted', finished_at=?, "
            "error='The server stopped during this job. It is safe to run it again.' "
            "WHERE status IN ('queued','running')",
            (now(),),
        )

    def submit(self, kind: str, work: Work) -> str:
        job_id = f"job_{uuid.uuid4().hex[:10]}"
        self.db.execute(
            "INSERT INTO jobs (job_id, kind, status, created_at) VALUES (?,?,'queued',?)",
            (job_id, kind, now()),
        )
        self._futures[job_id] = self._pool.submit(self._run, job_id, work)
        return job_id

    def _run(self, job_id: str, work: Work) -> None:
        def progress(fraction: float, message: str) -> None:
            self.db.execute(
                "UPDATE jobs SET progress=?, message=? WHERE job_id=?", (fraction, message, job_id)
            )

        self.db.execute("UPDATE jobs SET status='running' WHERE job_id=?", (job_id,))
        try:
            work(progress)
        except Exception as error:
            logger.exception("Job %s failed", job_id)
            self._finish(job_id, "failed", f"{type(error).__name__}: {error}")
        else:
            progress(1.0, "Done")
            self._finish(job_id, "succeeded", None)

    def _finish(self, job_id: str, status: str, error: str | None) -> None:
        self.db.execute(
            "UPDATE jobs SET status=?, error=?, finished_at=? WHERE job_id=?",
            (status, error, now(), job_id),
        )

    def get(self, job_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM jobs WHERE job_id=?", (job_id,))
        if row is None:
            raise KeyError(f"Unknown job {job_id}")
        return dict(row)

    def wait(self, job_id: str, timeout: float = 120) -> dict[str, Any]:
        self._futures[job_id].result(timeout)
        return self.get(job_id)
