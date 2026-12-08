"""Verify simulated member A's session revocation through public services."""

import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from campus_jobs.applications import BUSINESS_TIMEZONE
from campus_jobs.bootstrap import build_service, seed_demo_data
from campus_jobs.database import Database
from campus_jobs.models import BusinessError
from campus_jobs.users import SessionStore


class SessionTests(unittest.TestCase):
    """Check revocation without assuming a password-login implementation."""

    def test_revoked_token_cannot_submit(self):
        """A revoked session is rejected at the next business call."""
        with TemporaryDirectory() as directory:
            database = Database(Path(directory) / "sessions.sqlite3")
            database.initialize()
            now = datetime(2026, 12, 8, 9, tzinfo=BUSINESS_TIMEZONE)
            seed_demo_data(database, now)
            sessions = SessionStore()
            token = sessions.issue_for_authenticated_user(1)
            service = build_service(database, sessions, lambda: now)
            self.assertEqual([], service.query_applications(token))
            self.assertTrue(sessions.revoke(token))
            with self.assertRaises(BusinessError) as result:
                service.submit_application(token, 1)
            self.assertEqual("NOT_AUTHENTICATED", result.exception.code)
            with database.transaction(write=False) as tx:
                self.assertEqual(0, tx.execute(
                    "SELECT COUNT(*) FROM applications"
                ).fetchone()[0])

    def test_retries_and_invalid_tokens_are_safe(self):
        """Revoking the same or an unknown token is idempotent."""
        sessions = SessionStore()
        token = sessions.issue_for_authenticated_user(1)
        self.assertTrue(sessions.revoke(token))
        for invalid in (token, "unknown", "", None, 1, []):
            with self.subTest(value=invalid):
                self.assertFalse(sessions.revoke(invalid))

    def test_other_sessions_remain_valid(self):
        """Logging out one session does not log out another session."""
        sessions = SessionStore()
        first = sessions.issue_for_authenticated_user(1)
        second = sessions.issue_for_authenticated_user(1)
        third = sessions.issue_for_authenticated_user(2)
        sessions.revoke(first)
        self.assertIsNone(sessions.user_id(first))
        self.assertEqual(1, sessions.user_id(second))
        self.assertEqual(2, sessions.user_id(third))
