"""Test business boundaries, isolation, rollback and concurrent decisions."""

import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from campus_jobs.applications import BUSINESS_TIMEZONE
from campus_jobs.bootstrap import build_service, seed_demo_data
from campus_jobs.database import Database
from campus_jobs.models import BusinessError
from campus_jobs.users import SessionStore


class ApplicationTests(unittest.TestCase):
    """Use a fresh file database and trusted fixture sessions per test."""

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Database(Path(self.directory.name) / "test.sqlite3")
        self.database.initialize()
        self.now = datetime(2026, 11, 21, 9, tzinfo=BUSINESS_TIMEZONE)
        seed_demo_data(self.database, self.now)
        self.sessions = SessionStore()
        self.tokens = {
            uid: self.sessions.issue_for_authenticated_user(uid)
            for uid in range(1, 7)
        }
        self.service = build_service(
            self.database, self.sessions, lambda: self.now
        )

    def sql(self, statement, parameters=()):
        """Execute trusted fixture setup or inspection SQL."""
        with self.database.transaction() as tx:
            return tx.execute(statement, parameters).fetchall()

    def submit(self, student=1, job=1):
        """Submit through the public interface."""
        return self.service.submit_application(self.tokens[student], job)

    def decide(self, application, decision="accept", reason=None):
        """Process job one's application as its owner."""
        return self.service.decide_application(
            self.tokens[3], application.id, decision, reason
        )

    def assert_error(self, code, operation):
        """Assert the stable business error code, not exception wording."""
        with self.assertRaises(BusinessError) as captured:
            operation()
        self.assertEqual(code, captured.exception.code)

    def test_submit_calls_user_and_job_interfaces(self):
        """Integration calls both neighboring service interfaces."""
        with patch.object(
            self.service.users, "resolve_actor",
            wraps=self.service.users.resolve_actor,
        ) as users, patch.object(
            self.service.jobs, "read_job_context",
            wraps=self.service.jobs.read_job_context,
        ) as jobs:
            application = self.submit()
        self.assertEqual("pending", application.status)
        users.assert_called_once()
        jobs.assert_called_once()

    def test_duplicate_pending_and_accepted(self):
        """Both pending and accepted records prevent another submission."""
        application = self.submit()
        self.assert_error("DUPLICATE_APPLICATION", self.submit)
        self.decide(application)
        self.assert_error("DUPLICATE_APPLICATION", self.submit)
        self.assertEqual(1, len(self.sql("SELECT * FROM applications")))

    def test_withdraw_idempotent_and_reapply_same_id(self):
        """A retry is safe; reapplication updates time and keeps identity."""
        first = self.submit()
        self.now += timedelta(minutes=1)
        withdrawn = self.service.withdraw_application(self.tokens[1], first.id)
        repeat = self.service.withdraw_application(self.tokens[1], first.id)
        self.assertEqual(withdrawn, repeat)
        self.now += timedelta(minutes=1)
        restored = self.submit()
        self.assertEqual(first.id, restored.id)
        self.assertEqual("pending", restored.status)
        self.assertGreater(restored.submitted_at, first.submitted_at)
        self.assertIsNone(restored.processed_at)
        self.assertIsNone(restored.decision_reason)
        details = [r[0] for r in self.sql("SELECT detail FROM audit_logs")]
        self.assertIn("already_withdrawn", details)
        self.assertIn("restored", details)

    def test_rejected_cannot_reapply(self):
        """A rejection is a terminal state for this student/job pair."""
        self.decide(self.submit(), "reject", "时间不合适")
        self.assert_error("REAPPLICATION_FORBIDDEN", self.submit)

    def test_pending_does_not_reserve_quota(self):
        """Several pending applications may compete for one vacancy."""
        first, second = self.submit(), self.submit(2)
        self.assertEqual("pending", second.status)
        self.decide(first)
        self.assert_error("QUOTA_FULL", lambda: self.decide(second))
        self.assert_error("QUOTA_FULL", lambda: self.submit(6))
        rejected = self.decide(second, "reject", "名额已满")
        self.assertEqual("rejected", rejected.status)

    def test_job_statuses_and_deadline_boundary(self):
        """Only approved jobs strictly before the deadline accept entries."""
        for status in ("pending_review", "rejected"):
            with self.subTest(status=status):
                self.sql("UPDATE jobs SET status=? WHERE id=1", (status,))
                self.assert_error("JOB_UNAVAILABLE", self.submit)
        self.sql("UPDATE jobs SET status='approved' WHERE id=1")
        self.now += timedelta(days=1)
        self.assert_error("JOB_UNAVAILABLE", self.submit)
        self.now -= timedelta(seconds=1)
        self.assertEqual("pending", self.submit().status)

    def test_closed_job_blocks_new_but_allows_existing_decision(self):
        """Closing a job does not discard pending applications."""
        application = self.submit()
        self.sql(
            "UPDATE jobs SET status='closed', closed_at=?, "
            "close_reason='结束招募' WHERE id=1",
            (self.now.strftime("%Y-%m-%d %H:%M:%S"),),
        )
        self.assert_error("JOB_UNAVAILABLE", lambda: self.submit(2))
        self.assertEqual("accepted", self.decide(application).status)

    def test_expired_job_allows_existing_decision(self):
        """Existing pending applications remain processable after expiry."""
        application = self.submit()
        self.now += timedelta(days=1)
        self.assertEqual("accepted", self.decide(application).status)

    def test_profile_required(self):
        """Missing profile values cannot pass submission checks."""
        self.sql("UPDATE users SET contact=NULL WHERE id=1")
        self.assert_error("PROFILE_INCOMPLETE", self.submit)

    def test_role_and_disabled_account_rechecked(self):
        """Old sessions do not preserve a role or enabled status."""
        self.assert_error("FORBIDDEN", lambda: self.submit(3))
        self.sql("UPDATE users SET enabled=0 WHERE id=1")
        self.assert_error("ACCOUNT_DISABLED", self.submit)
        self.sql("UPDATE users SET enabled=1, role='employer' WHERE id=1")
        self.assert_error("FORBIDDEN", self.submit)

    def test_untrusted_identity_rejected_and_logged_anonymously(self):
        """Passing a user ID or fabricated token cannot establish identity."""
        for token in (1, "1", "forged", None):
            with self.subTest(token=token):
                self.assert_error("NOT_AUTHENTICATED", lambda: (
                    self.service.submit_application(token, 1)
                ))
        rows = self.sql("SELECT actor_id, detail FROM audit_logs")
        self.assertEqual(4, len(rows))
        self.assertTrue(all(r[0] is None for r in rows))

    def test_ownership_for_withdraw_and_decision(self):
        """Students and employers may mutate only their own records."""
        application = self.submit()
        self.assert_error("FORBIDDEN", lambda: (
            self.service.withdraw_application(self.tokens[2], application.id)
        ))
        for uid in (1, 4, 5):
            with self.subTest(uid=uid):
                self.assert_error("FORBIDDEN", lambda: (
                    self.service.decide_application(
                        self.tokens[uid], application.id, "accept"
                    )
                ))
        self.assertEqual("pending", self.service.query_applications(
            self.tokens[1]
        )[0].status)

    def test_query_ownership_and_pagination(self):
        """Filtering happens before pagination and excludes others' rows."""
        first, second, third = self.submit(), self.submit(2), self.submit(1, 2)
        query = self.service.query_applications
        self.assertEqual([first.id, third.id], [a.id for a in query(
            self.tokens[1]
        )])
        self.assertEqual([first.id, second.id], [a.id for a in query(
            self.tokens[3]
        )])
        self.assertEqual([third.id], [a.id for a in query(
            self.tokens[4]
        )])
        self.assertEqual([third.id], [a.id for a in query(
            self.tokens[1], limit=1, offset=1
        )])
        self.assert_error("FORBIDDEN", lambda: query(self.tokens[5]))
        for options in ({"limit": 0}, {"limit": 101}, {"offset": -1},
                        {"limit": True}, {"offset": "0"}):
            self.assert_error("INVALID_INPUT", lambda: query(
                self.tokens[1], **options
            ))

    def test_reason_and_decision_validation(self):
        """Reject requires a trimmed reason of 1 through 500 characters."""
        application = self.submit()
        for reason in (None, "  ", "a" * 501, 123):
            self.assert_error("INVALID_REASON", lambda: self.decide(
                application, "reject", reason
            ))
        self.assert_error("INVALID_INPUT", lambda: self.decide(
            application, "approve"
        ))
        result = self.decide(application, "reject", " " + "a" * 500 + " ")
        self.assertEqual(500, len(result.decision_reason))

    def test_missing_and_invalid_ids(self):
        """IDs are validated before SQL; absent records have stable errors."""
        for job_id in (0, -1, True, "1 OR 1=1"):
            self.assert_error("INVALID_INPUT", lambda: self.submit(1, job_id))
        self.assert_error("JOB_NOT_FOUND", lambda: self.submit(1, 999))
        self.assert_error("APPLICATION_NOT_FOUND", lambda: (
            self.service.withdraw_application(self.tokens[1], 999)
        ))

    def test_terminal_state_cannot_be_overwritten(self):
        """A completed decision cannot be withdrawn or decided again."""
        application = self.submit()
        self.decide(application)
        self.assert_error("STATE_CONFLICT", lambda: self.decide(application))
        self.assert_error("STATE_CONFLICT", lambda: (
            self.service.withdraw_application(self.tokens[1], application.id)
        ))

    def test_success_audit_failure_rolls_back_business_write(self):
        """A failed success log rolls back data, then records failure."""
        record = self.service.audit.record

        def fail_success(*args):
            if args[5] == "success":
                raise sqlite3.OperationalError("injected audit failure")
            record(*args)

        with patch.object(
            self.service.audit, "record", side_effect=fail_success
        ):
            self.assert_error("STORAGE_ERROR", self.submit)
        self.assertEqual([], self.sql("SELECT * FROM applications"))
        rows = self.sql("SELECT result, detail FROM audit_logs")
        self.assertEqual(
            [("failure", "STORAGE_ERROR")], [tuple(r) for r in rows]
        )

    def test_conditional_update_checks_row_count(self):
        """A zero-row update reports conflict without a success event."""
        application = self.submit()
        with patch.object(
            self.service.repository, "transition_pending", return_value=0
        ):
            self.assert_error(
                "STATE_CONFLICT", lambda: self.decide(application)
            )
        self.assertEqual("pending", self.sql(
            "SELECT status FROM applications"
        )[0][0])

    def test_concurrent_accepts_cannot_overbook(self):
        """Two real connections compete for the last vacancy."""
        first, second = self.submit(), self.submit(2)
        barrier = Barrier(2)

        def accept(application):
            barrier.wait(timeout=5)
            try:
                return self.decide(application).status.value
            except BusinessError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(accept, (first, second)))
        self.assertCountEqual(["accepted", "QUOTA_FULL"], results)
        states = [r[0] for r in self.sql("SELECT status FROM applications")]
        self.assertCountEqual(["accepted", "pending"], states)

    def test_concurrent_withdraw_and_accept_have_one_winner(self):
        """Concurrent state changes cannot overwrite each other."""
        application = self.submit()
        barrier = Barrier(2)

        def compete(withdraw):
            barrier.wait(timeout=5)
            try:
                if withdraw:
                    return self.service.withdraw_application(
                        self.tokens[1], application.id
                    ).status.value
                return self.decide(application).status.value
            except BusinessError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(compete, (True, False)))
        self.assertEqual(1, results.count("STATE_CONFLICT"))
        final = self.sql("SELECT status FROM applications")[0][0]
        self.assertIn(final, ("accepted", "withdrawn"))
        self.assertIn(final, results)

    def test_schema_constraints_and_no_database_overwrite(self):
        """Keep the previous design's foreign keys and unique pair intact."""
        self.submit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.sql(
                "INSERT INTO applications "
                "(student_id,job_id,status,submitted_at,updated_at) "
                "SELECT student_id,job_id,status,submitted_at,updated_at "
                "FROM applications"
            )
        self.assertEqual([], self.sql("PRAGMA foreign_key_check"))
        with self.assertRaises(FileExistsError):
            self.database.initialize()
        self.assertEqual(1, len(self.sql("SELECT * FROM applications")))


if __name__ == "__main__":
    unittest.main()
