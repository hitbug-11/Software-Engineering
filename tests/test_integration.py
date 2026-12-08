"""Exercise real service boundaries, transactions and persisted results."""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from campus_jobs.applications import BUSINESS_TIMEZONE
from campus_jobs.bootstrap import build_service, seed_demo_data
from campus_jobs.database import Database
from campus_jobs.models import BusinessError
from campus_jobs.users import SessionStore


class IntegrationFixture(unittest.TestCase):
    """Fresh storage and real dependencies for every test method."""

    def initial_time(self):
        return datetime(2026, 12, 8, 9, tzinfo=BUSINESS_TIMEZONE)

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.database = Database(self.directory / "integration.db")
        self.database.initialize()
        self.now = self.initial_time()
        seed_demo_data(self.database, self.now)
        self.sessions = SessionStore()
        self.tokens = {
            uid: self.sessions.issue_for_authenticated_user(uid)
            for uid in (1, 2, 3, 4, 5, 6)
        }
        self.service = build_service(
            self.database, self.sessions, lambda: self.now
        )

    def rows(self, statement, parameters=()):
        with self.database.transaction(write=False) as tx:
            return [tuple(row) for row in tx.execute(statement, parameters)]

    def available(self):
        with self.database.transaction(write=False) as tx:
            return [job.id for job in self.service.jobs.list_available_jobs(
                tx, self.now
            )]

    def assert_error(self, code, operation):
        with self.assertRaises(BusinessError) as result:
            operation()
        self.assertEqual(code, result.exception.code)


class ClockIntegrationTests(IntegrationFixture):
    """Fixture loading and business readers must share one time convention."""

    def initial_time(self):
        return datetime(2026, 12, 8, 1, tzinfo=timezone.utc)

    def test_utc_seed_persists_business_timezone(self):
        """IT01: equal instants seed equal business timestamps."""
        other = Database(self.directory / "shanghai.db")
        other.initialize()
        seed_demo_data(other, self.now.astimezone(BUSINESS_TIMEZONE))
        query = (
            "SELECT submitted_at, deadline, starts_at, ends_at "
            "FROM jobs ORDER BY id"
        )
        with other.transaction(write=False) as tx:
            expected = [tuple(row) for row in tx.execute(query)]
        self.assertEqual(expected, self.rows(query))
        self.assertEqual(
            [("2026-12-07 09:00:00",)] * 6,
            self.rows("SELECT created_at FROM users ORDER BY id"),
        )

    def test_utc_seed_preserves_deadline_across_interfaces(self):
        """IT02: at +20h, listing and submission still have four hours."""
        self.now += timedelta(hours=20)
        with self.subTest(interface="available jobs"):
            self.assertEqual([1, 2], self.available())
        with self.subTest(interface="submit application"):
            result = self.service.submit_application(self.tokens[1], 1)
            self.assertEqual("pending", result.status.value)
            self.assertEqual("2026-12-09 05:00:00", result.submitted_at)
        self.now += timedelta(hours=4)
        self.assertEqual([], self.available())
        self.assert_error("JOB_UNAVAILABLE", lambda: (
            self.service.submit_application(self.tokens[2], 1)
        ))
