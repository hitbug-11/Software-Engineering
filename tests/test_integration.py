"""Exercise real service boundaries, transactions and persisted results."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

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

    def test_invalid_seed_clock_writes_nothing(self):
        """IT03: reject undefined time conventions before the first write."""
        values = (datetime(2026, 12, 8, 9), None, "2026-12-08T01:00Z")
        for index, value in enumerate(values):
            with self.subTest(value=value):
                database = Database(self.directory / f"invalid{index}.db")
                database.initialize()
                with self.assertRaisesRegex(ValueError, "timezone-aware"):
                    seed_demo_data(database, value)
                with database.transaction(write=False) as tx:
                    for table in ("users", "jobs"):
                        self.assertEqual(0, tx.execute(
                            f"SELECT COUNT(*) FROM {table}"
                        ).fetchone()[0])


class WorkflowIntegrationTests(IntegrationFixture):
    """Integrate public interfaces with real repositories and SQLite."""

    def test_application_lifecycle_updates_both_readers(self):
        """IT04: submit, query, withdraw, restore and accept one record."""
        self.assertEqual([1, 2], self.available())
        application = self.service.submit_application(self.tokens[1], 1)
        for user in (1, 3):
            self.assertEqual([application], self.service.query_applications(
                self.tokens[user]
            ))
        self.assertEqual("withdrawn", self.service.withdraw_application(
            self.tokens[1], application.id
        ).status.value)
        restored = self.service.submit_application(self.tokens[1], 1)
        self.assertEqual(application.id, restored.id)
        self.assertEqual([1, 2], self.available())
        accepted = self.service.decide_application(
            self.tokens[3], restored.id, "accept"
        )
        self.assertEqual("accepted", accepted.status.value)
        self.assertEqual([accepted], self.service.query_applications(
            self.tokens[1]
        ))
        self.assertEqual([2], self.available())
        self.assertEqual([(4,)], self.rows(
            "SELECT COUNT(*) FROM audit_logs WHERE result='success'"
        ))
        self.assertEqual([], self.rows("PRAGMA foreign_key_check"))

    def test_stale_listing_does_not_reserve_quota(self):
        """IT05: revalidate a listing after another service fills the job."""
        snapshot = self.available()
        other = build_service(
            Database(self.database.path), self.sessions, lambda: self.now
        )
        competing = other.submit_application(self.tokens[2], 1)
        other.decide_application(self.tokens[3], competing.id, "accept")
        self.assertIn(1, snapshot)
        self.assert_error("QUOTA_FULL", lambda: (
            self.service.submit_application(self.tokens[1], 1)
        ))
        self.assertEqual([], self.service.query_applications(self.tokens[1]))
        self.assertEqual([2], self.available())
        self.assertEqual([("QUOTA_FULL",)], self.rows(
            "SELECT detail FROM audit_logs WHERE result='failure'"
        ))

    def test_identity_changes_reach_existing_services(self):
        """IT06: ownership, persisted disablement and single-token revoke."""
        first = self.service.submit_application(self.tokens[1], 1)
        second = self.service.submit_application(self.tokens[2], 2)
        for user, expected in ((1, first), (2, second), (3, first),
                               (4, second)):
            self.assertEqual([expected], self.service.query_applications(
                self.tokens[user]
            ))
        self.assert_error("FORBIDDEN", lambda: (
            self.service.withdraw_application(self.tokens[2], first.id)
        ))
        with self.database.transaction() as tx:
            tx.execute("UPDATE users SET enabled=0 WHERE id=1")
        self.assert_error("ACCOUNT_DISABLED", lambda: (
            self.service.query_applications(self.tokens[1])
        ))
        with self.database.transaction() as tx:
            tx.execute("UPDATE users SET enabled=1 WHERE id=1")
        other_token = self.sessions.issue_for_authenticated_user(1)
        self.assertTrue(self.sessions.revoke(self.tokens[1]))
        self.assert_error("NOT_AUTHENTICATED", lambda: (
            self.service.query_applications(self.tokens[1])
        ))
        self.assertEqual([first], self.service.query_applications(other_token))

    def test_audit_failure_rolls_back_acceptance_and_allows_retry(self):
        """IT07: real SQL failure rolls back state before failure auditing."""
        application = self.service.submit_application(self.tokens[1], 1)
        with self.database.transaction() as tx:
            tx.execute("""
                CREATE TRIGGER fail_accept_audit BEFORE INSERT ON audit_logs
                WHEN NEW.result='success'
                  AND NEW.action='decide_application'
                BEGIN SELECT RAISE(ABORT, 'injected audit failure'); END
            """)
        self.assert_error("STORAGE_ERROR", lambda: (
            self.service.decide_application(
                self.tokens[3], application.id, "accept"
            )
        ))
        self.assertEqual([("pending", None)], self.rows(
            "SELECT status, processed_at FROM applications WHERE id=?",
            (application.id,),
        ))
        self.assertEqual([1, 2], self.available())
        self.assertEqual([("failure", "STORAGE_ERROR")], self.rows(
            "SELECT result, detail FROM audit_logs "
            "WHERE action='decide_application'"
        ))
        with self.database.transaction() as tx:
            tx.execute("DROP TRIGGER fail_accept_audit")
        self.service.decide_application(
            self.tokens[3], application.id, "accept"
        )
        self.assertEqual([("accepted",)], self.rows(
            "SELECT status FROM applications WHERE id=?", (application.id,)
        ))
        self.assertEqual([2], self.available())
        self.assertEqual([("failure",), ("success",)], self.rows(
            "SELECT result FROM audit_logs "
            "WHERE action='decide_application' ORDER BY id"
        ))

    def test_two_services_compete_for_one_remaining_place(self):
        """IT08: independent connections cannot over-allocate one place."""
        applicants = [self.service.submit_application(self.tokens[uid], 1)
                      for uid in (1, 2)]
        services = [build_service(
            Database(self.database.path), self.sessions, lambda: self.now
        ) for _ in range(2)]
        barrier = Barrier(2)

        def accept(index):
            barrier.wait(timeout=5)
            try:
                return services[index].decide_application(
                    self.tokens[3], applicants[index].id, "accept"
                ).status.value
            except BusinessError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(accept, range(2)))
        self.assertCountEqual(["accepted", "QUOTA_FULL"], results)
        self.assertCountEqual([("accepted",), ("pending",)], self.rows(
            "SELECT status FROM applications"
        ))
        self.assertCountEqual([("success", "accepted"),
                               ("failure", "QUOTA_FULL")], self.rows(
            "SELECT result, detail FROM audit_logs "
            "WHERE action='decide_application'"
        ))
        self.assertEqual([2], self.available())
        self.assertEqual([], self.rows("PRAGMA foreign_key_check"))

    def test_job_closure_blocks_new_but_keeps_pending_decisions(self):
        """IT09: job state updates propagate without losing old work."""
        application = self.service.submit_application(self.tokens[1], 1)
        self.assertEqual([1, 2], self.available())
        with self.database.transaction() as tx:
            tx.execute(
                "UPDATE jobs SET status='closed', "
                "closed_at='2026-12-08 09:00:00', "
                "close_reason='招聘结束' WHERE id=1"
            )
        self.assertEqual([2], self.available())
        self.assert_error("JOB_UNAVAILABLE", lambda: (
            self.service.submit_application(self.tokens[2], 1)
        ))
        accepted = self.service.decide_application(
            self.tokens[3], application.id, "accept"
        )
        self.assertEqual("accepted", accepted.status.value)
        self.assertEqual([accepted], self.service.query_applications(
            self.tokens[1]
        ))

    def test_rejection_persists_across_service_reconstruction(self):
        """IT10: database-backed decisions survive rebuilding services."""
        application = self.service.submit_application(self.tokens[1], 1)
        rejected = self.service.decide_application(
            self.tokens[3], application.id, "reject", "  时间不合适  "
        )
        reopened = build_service(
            Database(self.database.path), self.sessions, lambda: self.now
        )
        self.assertEqual([rejected], reopened.query_applications(
            self.tokens[1]
        ))
        self.assertEqual([("rejected", "时间不合适")], self.rows(
            "SELECT status, decision_reason FROM applications"
        ))
        self.assert_error("REAPPLICATION_FORBIDDEN", lambda: (
            reopened.submit_application(self.tokens[1], 1)
        ))
        self.assert_error("STATE_CONFLICT", lambda: (
            reopened.withdraw_application(self.tokens[1], application.id)
        ))
        self.assertEqual([(1,)], self.rows(
            "SELECT COUNT(*) FROM applications"
        ))
        self.assertEqual([], self.rows("PRAGMA foreign_key_check"))
