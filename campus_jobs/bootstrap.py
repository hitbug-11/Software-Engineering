"""Compose services and load isolated demonstration fixtures."""

from datetime import datetime, timedelta
from typing import Callable

from .applications import ApplicationService, BUSINESS_TIMEZONE, current_time
from .database import Database
from .jobs import JobService
from .repository import AuditRepository, Repository
from .users import SessionStore, UserService


def build_service(
    database: Database, sessions: SessionStore,
    clock: Callable[[], datetime] = current_time,
) -> ApplicationService:
    """Wire interfaces explicitly; importing a module has no side effects."""
    repository = Repository()
    return ApplicationService(
        database, UserService(sessions, repository),
        JobService(repository), repository, AuditRepository(), clock,
    )


def seed_demo_data(database: Database, now: datetime) -> None:
    """Insert fictitious users/jobs into a newly initialized demo database.

    Password fields deliberately contain an unusable marker. This fixture
    loader neither implements login nor creates usable login credentials.
    """
    if (
        not isinstance(now, datetime) or now.tzinfo is None
        or now.utcoffset() is None
    ):
        raise ValueError("Fixture time must be a timezone-aware datetime")
    now = now.astimezone(BUSINESS_TIMEZONE)

    def stamp(days: int) -> str:
        return (now + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

    accounts = [
        (1, "student_one", "student", "演示学生甲"),
        (2, "student_two", "student", "演示学生乙"),
        (3, "employer_one", "employer", "演示招聘方甲"),
        (4, "employer_two", "employer", "演示招聘方乙"),
        (5, "admin_demo", "admin", "演示管理员"),
        (6, "student_three", "student", "演示学生丙"),
    ]
    with database.transaction() as tx:
        tx.executemany(
            "INSERT INTO users "
            "(id, username, password_hash, role, display_name, contact, "
            "created_at) VALUES (?, ?, '!demo-login-disabled!', ?, ?, ?, ?)",
            [(uid, name, role, label, "demo@example.invalid", stamp(-1))
             for uid, name, role, label in accounts],
        )
        tx.executemany(
            "INSERT INTO jobs (id, employer_id, title, content, location, "
            "starts_at, ends_at, wage_cents, pay_unit, headcount, deadline, "
            "status, submitted_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 2000, 'hour', ?, ?, 'approved', ?)",
            [(jid, owner, "图书整理助理", "整理图书与登记", "校内图书馆",
              stamp(2), stamp(3), quota, stamp(1), stamp(-1))
             for jid, owner, quota in [(1, 3, 1), (2, 4, 2)]],
        )
