"""Regression tests for SQLite integer binding boundaries (lab-eight TDD)."""

import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from campus_jobs.applications import BUSINESS_TIMEZONE
from campus_jobs.bootstrap import build_service, seed_demo_data
from campus_jobs.database import Database
from campus_jobs.models import BusinessError
from campus_jobs.users import SessionStore


class IntegerBoundaryTests(unittest.TestCase):
    """Reject out-of-range values before handing them to SQLite."""

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Database(Path(self.directory.name) / "boundary.db")
        self.database.initialize()
        self.now = datetime(2026, 12, 8, 9, tzinfo=BUSINESS_TIMEZONE)
        seed_demo_data(self.database, self.now)
        sessions = SessionStore()
        self.token = sessions.issue_for_authenticated_user(1)
        self.employer = sessions.issue_for_authenticated_user(3)
        self.service = build_service(self.database, sessions, lambda: self.now)

    def assert_business_error(self, code, operation):
        """An implementation exception must not escape a public interface."""
        with self.assertRaises(BusinessError) as caught:
            operation()
        self.assertEqual(code, caught.exception.code)

    def test_id_above_sqlite_max_is_rejected(self):
        """The first unbindable positive integer is an input error."""
        too_large = 2 ** 63
        operations = (
            lambda: self.service.submit_application(self.token, too_large),
            lambda: self.service.withdraw_application(self.token, too_large),
            lambda: self.service.decide_application(
                self.employer, too_large, "accept"
            ),
        )
        for operation in operations:
            with self.subTest(operation=operations.index(operation)):
                self.assert_business_error("INVALID_INPUT", operation)
        with self.database.transaction(write=False) as tx:
            self.assertEqual(0, tx.execute(
                "SELECT COUNT(*) FROM applications"
            ).fetchone()[0])
            self.assertEqual(3, tx.execute(
                "SELECT COUNT(*) FROM audit_logs WHERE result='failure' "
                "AND detail='INVALID_INPUT'"
            ).fetchone()[0])

    def test_offset_above_sqlite_max_is_rejected(self):
        """Pagination must validate the storage upper bound, not just sign."""
        self.assert_business_error("INVALID_INPUT", lambda: (
            self.service.query_applications(self.token, offset=2 ** 63)
        ))

    def test_sqlite_max_remains_a_valid_boundary(self):
        """The largest bindable ID is absent, rather than invalid."""
        maximum = 2 ** 63 - 1
        self.assert_business_error("JOB_NOT_FOUND", lambda: (
            self.service.submit_application(self.token, maximum)
        ))
        self.assert_business_error("APPLICATION_NOT_FOUND", lambda: (
            self.service.withdraw_application(self.token, maximum)
        ))
        self.assertEqual([], self.service.query_applications(
            self.token, offset=maximum
        ))

    def test_pagination_lower_and_upper_limits(self):
        """Check both valid endpoints and neighboring invalid values."""
        for limit in (1, 100):
            with self.subTest(limit=limit):
                self.assertEqual([], self.service.query_applications(
                    self.token, limit=limit, offset=0
                ))
        for options in (
            {"limit": 0}, {"limit": 101}, {"limit": True},
            {"offset": -1}, {"offset": True}, {"offset": "0"},
        ):
            with self.subTest(options=options):
                self.assert_business_error("INVALID_INPUT", lambda: (
                    self.service.query_applications(self.token, **options)
                ))
