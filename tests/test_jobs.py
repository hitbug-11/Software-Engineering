"""Verify simulated member B's availability-query module and boundaries."""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from campus_jobs.applications import BUSINESS_TIMEZONE
from campus_jobs.bootstrap import build_service, seed_demo_data
from campus_jobs.database import Database
from campus_jobs.models import BusinessError
from campus_jobs.users import SessionStore


class JobQueryTests(unittest.TestCase):
    """Use real storage to distinguish pending applications from quota use."""

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Database(Path(self.directory.name) / "jobs.sqlite3")
        self.database.initialize()
        self.now = datetime(2026, 12, 8, 9, tzinfo=BUSINESS_TIMEZONE)
        seed_demo_data(self.database, self.now)
        self.sessions = SessionStore()
        self.service = build_service(
            self.database, self.sessions, lambda: self.now
        )

    def available(self, now=None, limit=20):
        """Read through the public job interface inside a read transaction."""
        with self.database.transaction(write=False) as tx:
            return self.service.jobs.list_available_jobs(
                tx, self.now if now is None else now, limit=limit
            )

    def test_eligible_jobs_order_and_limit(self):
        """An explicit ordering makes the bounded result reproducible."""
        self.assertEqual([1, 2], [job.id for job in self.available()])
        self.assertEqual([1], [job.id for job in self.available(limit=1)])

    def test_pending_does_not_consume_quota_but_accepted_does(self):
        """Only accepted applications exclude a fully booked job."""
        student = self.sessions.issue_for_authenticated_user(1)
        employer = self.sessions.issue_for_authenticated_user(3)
        application = self.service.submit_application(student, 1)
        self.assertEqual([1, 2], [job.id for job in self.available()])
        self.service.decide_application(employer, application.id, "accept")
        self.assertEqual([2], [job.id for job in self.available()])

    def test_unapproved_and_closed_jobs_are_hidden(self):
        """Filtering uses persisted status, including valid closed metadata."""
        for status in ("pending_review", "rejected", "closed"):
            with self.subTest(status=status):
                closed = status == "closed"
                with self.database.transaction() as tx:
                    tx.execute(
                        "UPDATE jobs SET status=?, closed_at=?, "
                        "close_reason=? WHERE id=1",
                        (status, self.now.strftime("%Y-%m-%d %H:%M:%S")
                         if closed else None, "招募结束" if closed else None),
                    )
                self.assertEqual([2], [job.id for job in self.available()])

    def test_deadline_and_timezone_normalization(self):
        """The deadline itself is excluded; equivalent UTC time agrees."""
        deadline = self.now + timedelta(days=1)
        self.assertEqual(2, len(self.available(
            now=deadline - timedelta(seconds=1)
        )))
        self.assertEqual([], self.available(now=deadline))
        self.assertEqual(
            self.available(), self.available(now=self.now.astimezone(
                timezone.utc
            ))
        )

    def test_invalid_clock_and_limit(self):
        """Reject ambiguous naive dates and invalid result limits."""
        for now in ("2026-12-08", self.now.replace(tzinfo=None)):
            with self.subTest(now=now), self.assertRaises(BusinessError):
                self.available(now=now)
        for limit in (0, 101, True, "1"):
            with self.subTest(limit=limit), self.assertRaises(BusinessError):
                self.available(limit=limit)
