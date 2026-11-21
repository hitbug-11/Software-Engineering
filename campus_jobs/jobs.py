"""Read-only job-module interface required by application processing."""

import sqlite3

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
