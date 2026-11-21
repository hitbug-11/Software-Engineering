"""Typed business records and errors shared by service boundaries."""

from dataclasses import dataclass
from enum import Enum


class Role(str, Enum):
    """Roles persisted in the users table."""

    STUDENT = "student"
    EMPLOYER = "employer"
    ADMIN = "admin"


class ApplicationStatus(str, Enum):
    """States of the single application belonging to a student/job pair."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class BusinessError(Exception):
    """Expose a stable error code and a safe, user-facing explanation."""

    def __init__(self, code: str, message: str) -> None:
        """Initialize the error without exposing database diagnostics."""
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Actor:
    """Represent an enabled user resolved from a server-owned session."""

    id: int
    role: Role


@dataclass(frozen=True)
class JobContext:
    """Provide the facts needed by the application module."""

    id: int
    employer_id: int
    status: str
    deadline: str
    headcount: int


@dataclass(frozen=True)
class Application:
    """Return an immutable snapshot; changes must pass through the service."""

    id: int
    student_id: int
    job_id: int
    status: ApplicationStatus
    submitted_at: str
    processed_at: str | None
    decision_reason: str | None
    updated_at: str
