"""Read-only job-module interface required by application processing."""

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from .models import BusinessError, JobContext
from .repository import Repository


class JobService:
    """Expose job facts without calling back into the application module."""

    def __init__(self, repository: Repository) -> None:
        """Inject the shared data-access implementation."""
        self.repository = repository

    def read_job_context(
        self, job_id: int, tx: sqlite3.Connection
    ) -> JobContext:
        """Read facts; callers decide whether validity is required."""
        job = self.repository.read_job(tx, job_id)
        if job is None:
            raise BusinessError("JOB_NOT_FOUND", "岗位不存在")
        return job

    def list_available_jobs(
        self, tx: sqlite3.Connection, now: datetime, *, limit: int = 20
    ) -> list[JobContext]:
        """Read eligible job contexts using a trusted server clock.

        Results are a snapshot, not a reservation. Submission must recheck
        availability inside its own write transaction.
        """
        if (
            not isinstance(now, datetime) or now.tzinfo is None
            or now.utcoffset() is None
            or type(limit) is not int or not 1 <= limit <= 100
        ):
            raise BusinessError("INVALID_INPUT", "时间或查询数量不合法")
        timestamp = now.astimezone(ZoneInfo("Asia/Shanghai")).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        return self.repository.list_available_jobs(tx, timestamp, limit)
