"""Parameterized persistence operations; callers own the transaction."""

import sqlite3

from .models import Actor, Application, ApplicationStatus, JobContext, Role


def _application(row: sqlite3.Row | None) -> Application | None:
    if row is None:
        return None
    values = dict(row)
    values["status"] = ApplicationStatus(values["status"])
    return Application(**values)


class Repository:
    """Read and update records without opening or committing transactions."""

    def read_user(
        self, tx: sqlite3.Connection, user_id: int
    ) -> sqlite3.Row | None:
        """Read identity and profile fields, excluding password hashes."""
        return tx.execute(
            "SELECT id, role, enabled, display_name, contact "
            "FROM users WHERE id = ?", (user_id,)
        ).fetchone()

    def read_job(
        self, tx: sqlite3.Connection, job_id: int
    ) -> JobContext | None:
        """Return the job facts exposed to application services."""
        row = tx.execute(
            "SELECT id, employer_id, status, deadline, headcount "
            "FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
        return JobContext(**dict(row)) if row is not None else None

    def read_application(
        self, tx: sqlite3.Connection, application_id: int
    ) -> Application | None:
        """Read a record by primary key; authorization belongs to services."""
        return _application(tx.execute(
            "SELECT * FROM applications WHERE id = ?", (application_id,)
        ).fetchone())

    def list_available_jobs(
        self, tx: sqlite3.Connection, now: str, limit: int
    ) -> list[JobContext]:
        """Filter approved, unexpired jobs with remaining acceptance quota."""
        rows = tx.execute(
            "SELECT j.id, j.employer_id, j.status, j.deadline, j.headcount "
            "FROM jobs j WHERE j.status = 'approved' AND j.deadline > ? "
            "AND (SELECT COUNT(*) FROM applications a "
            "WHERE a.job_id = j.id AND a.status = 'accepted') < j.headcount "
            "ORDER BY j.deadline, j.id LIMIT ?", (now, limit),
        ).fetchall()
        return [JobContext(**dict(row)) for row in rows]

    def find_application(
        self, tx: sqlite3.Connection, student_id: int, job_id: int
    ) -> Application | None:
        """Read the unique student/job pair."""
        return _application(tx.execute(
            "SELECT * FROM applications WHERE student_id = ? AND job_id = ?",
            (student_id, job_id),
        ).fetchone())

    def count_accepted(self, tx: sqlite3.Connection, job_id: int) -> int:
        """Derive quota consumption from accepted records, without a cache."""
        return tx.execute(
            "SELECT COUNT(*) FROM applications "
            "WHERE job_id = ? AND status = 'accepted'", (job_id,)
        ).fetchone()[0]

    def create_application(
        self, tx: sqlite3.Connection, student_id: int, job_id: int, now: str
    ) -> int:
        """Insert one pending application under the database unique key."""
        cursor = tx.execute(
            "INSERT INTO applications "
            "(student_id, job_id, status, submitted_at, updated_at) "
            "VALUES (?, ?, 'pending', ?, ?)",
            (student_id, job_id, now, now),
        )
        return cursor.lastrowid

    def restore_application(
        self, tx: sqlite3.Connection, application_id: int, now: str
    ) -> int:
        """Restore a withdrawn record and return the affected-row count."""
        return tx.execute(
            "UPDATE applications SET status = 'pending', submitted_at = ?, "
            "updated_at = ?, processed_at = NULL, decision_reason = NULL "
            "WHERE id = ? AND status = 'withdrawn'",
            (now, now, application_id),
        ).rowcount

    def transition_pending(
        self, tx: sqlite3.Connection, application_id: int,
        status: ApplicationStatus, now: str, reason: str | None = None,
    ) -> int:
        """Update only pending records, preserving concurrent state changes."""
        processed_at = (
            None if status is ApplicationStatus.WITHDRAWN else now
        )
        return tx.execute(
            "UPDATE applications SET status = ?, processed_at = ?, "
            "decision_reason = ?, updated_at = ? "
            "WHERE id = ? AND status = 'pending'",
            (status.value, processed_at, reason, now, application_id),
        ).rowcount

    def list_applications(
        self, tx: sqlite3.Connection, actor: Actor, limit: int, offset: int
    ) -> list[Application]:
        """Filter in SQL so unauthorized rows never reach the caller."""
        if actor.role is Role.STUDENT:
            sql = "SELECT a.* FROM applications a WHERE a.student_id = ? "
        else:
            sql = (
                "SELECT a.* FROM applications a "
                "JOIN jobs j ON j.id = a.job_id WHERE j.employer_id = ? "
            )
        rows = tx.execute(
            sql + "ORDER BY a.id LIMIT ? OFFSET ?",
            (actor.id, limit, offset),
        ).fetchall()
        return [_application(row) for row in rows]


class AuditRepository:
    """Persist events without storing session tokens or passwords."""

    def record(
        self, tx: sqlite3.Connection, actor_id: int | None, action: str,
        object_type: str, object_ref: str, result: str, detail: str, now: str,
    ) -> None:
        """Append one event to the caller's current transaction."""
        tx.execute(
            "INSERT INTO audit_logs "
            "(actor_id, action, object_type, object_ref, result, detail, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (actor_id, action, object_type, object_ref, result, detail, now),
        )
