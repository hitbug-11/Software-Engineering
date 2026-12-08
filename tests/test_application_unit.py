"""Isolated application-service unit tests using autospecced collaborators."""

import sqlite3
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import create_autospec, sentinel

from campus_jobs.applications import (
    ApplicationService, BUSINESS_TIMEZONE, current_time,
)
from campus_jobs.database import Database
from campus_jobs.jobs import JobService
from campus_jobs.models import (
    Actor, Application, ApplicationStatus, BusinessError, JobContext, Role,
)
from campus_jobs.repository import AuditRepository, Repository
from campus_jobs.users import SessionStore, UserService


class ApplicationUnitTests(unittest.TestCase):
    """Check service decisions without opening SQLite or writing any files."""

    def setUp(self):
        self.database = create_autospec(Database, instance=True)
        self.database.transaction.return_value.__enter__.return_value = (
            sentinel.tx
        )
        self.users = create_autospec(UserService, instance=True)
        self.users.sessions = create_autospec(SessionStore, instance=True)
        self.jobs = create_autospec(JobService, instance=True)
        self.repo = create_autospec(Repository, instance=True)
        self.audit = create_autospec(AuditRepository, instance=True)
        self.now = datetime(2026, 12, 8, 9, tzinfo=BUSINESS_TIMEZONE)
        self.stamp = "2026-12-08 09:00:00"
        self.actor = Actor(1, Role.STUDENT)
        self.job = JobContext(1, 3, "approved", "2026-12-09 09:00:00", 1)
        self.pending = Application(
            11, 1, 1, ApplicationStatus.PENDING,
            self.stamp, None, None, self.stamp,
        )
        self.users.resolve_actor.return_value = self.actor
        self.users.sessions.user_id.return_value = 1
        self.jobs.read_job_context.return_value = self.job
        self.repo.read_user.return_value = {"id": 1}
        self.repo.find_application.return_value = None
        self.repo.count_accepted.return_value = 0
        self.repo.create_application.return_value = 11
        self.repo.read_application.return_value = self.pending
        self.repo.restore_application.return_value = 1
        self.repo.transition_pending.return_value = 1
        self.service = ApplicationService(
            self.database, self.users, self.jobs, self.repo, self.audit,
            lambda: self.now,
        )

    def assert_error(self, code, operation):
        with self.assertRaises(BusinessError) as result:
            operation()
        self.assertEqual(code, result.exception.code)
        return result.exception

    def submit(self):
        return self.service.submit_application("session", 1)

    def test_submit_creates_pending_and_success_audit(self):
        self.assertEqual(self.pending, self.submit())
        self.users.require_student_profile.assert_called_once_with(
            self.actor, sentinel.tx
        )
        self.repo.create_application.assert_called_once_with(
            sentinel.tx, 1, 1, self.stamp
        )
        self.audit.record.assert_called_once_with(
            sentinel.tx, 1, "submit_application", "application", "11",
            "success", "created", self.stamp,
        )

    def test_existing_nonwithdrawn_application_blocks_creation(self):
        for state, code in (
            (ApplicationStatus.PENDING, "DUPLICATE_APPLICATION"),
            (ApplicationStatus.ACCEPTED, "DUPLICATE_APPLICATION"),
            (ApplicationStatus.REJECTED, "REAPPLICATION_FORBIDDEN"),
        ):
            with self.subTest(state=state):
                self.repo.find_application.return_value = replace(
                    self.pending, status=state
                )
                self.assert_error(code, self.submit)
        self.repo.create_application.assert_not_called()
        self.repo.restore_application.assert_not_called()

    def test_withdrawn_application_restores_original_id(self):
        self.repo.find_application.return_value = replace(
            self.pending, status=ApplicationStatus.WITHDRAWN
        )
        self.assertEqual(11, self.submit().id)
        self.repo.restore_application.assert_called_once_with(
            sentinel.tx, 11, self.stamp
        )
        self.repo.create_application.assert_not_called()
        self.assertEqual("restored", self.audit.record.call_args.args[6])

    def test_lost_restore_race_has_no_success_audit(self):
        self.repo.find_application.return_value = replace(
            self.pending, status=ApplicationStatus.WITHDRAWN
        )
        self.repo.restore_application.return_value = 0
        self.assert_error("STATE_CONFLICT", self.submit)
        self.repo.create_application.assert_not_called()
        self.assertEqual("failure", self.audit.record.call_args.args[5])

    def test_unavailable_or_deadline_job_does_not_create(self):
        for job in (
            replace(self.job, status="closed"),
            replace(self.job, deadline=self.stamp),
        ):
            with self.subTest(job=job):
                self.jobs.read_job_context.return_value = job
                self.assert_error("JOB_UNAVAILABLE", self.submit)
        self.repo.create_application.assert_not_called()

    def test_full_quota_blocks_submission(self):
        self.repo.count_accepted.return_value = 1
        self.assert_error("QUOTA_FULL", self.submit)
        self.repo.create_application.assert_not_called()

    def test_withdraw_pending_transitions_once(self):
        withdrawn = replace(self.pending, status=ApplicationStatus.WITHDRAWN)
        self.repo.read_application.side_effect = [self.pending, withdrawn]
        self.assertEqual(withdrawn, self.service.withdraw_application(
            "session", 11
        ))
        self.repo.transition_pending.assert_called_once_with(
            sentinel.tx, 11, ApplicationStatus.WITHDRAWN, self.stamp
        )

    def test_repeated_withdrawal_does_not_rewrite_state(self):
        withdrawn = replace(self.pending, status=ApplicationStatus.WITHDRAWN)
        self.repo.read_application.return_value = withdrawn
        self.assertEqual(withdrawn, self.service.withdraw_application(
            "session", 11
        ))
        self.repo.transition_pending.assert_not_called()
        self.assertEqual(
            "already_withdrawn", self.audit.record.call_args.args[6]
        )

    def test_owner_can_accept_with_remaining_quota(self):
        self.users.resolve_actor.return_value = Actor(3, Role.EMPLOYER)
        accepted = replace(
            self.pending, status=ApplicationStatus.ACCEPTED,
            processed_at=self.stamp,
        )
        self.repo.read_application.side_effect = [self.pending, accepted]
        self.assertEqual(accepted, self.service.decide_application(
            "owner", 11, "accept"
        ))
        self.repo.transition_pending.assert_called_once_with(
            sentinel.tx, 11, ApplicationStatus.ACCEPTED, self.stamp, None
        )

    def test_full_quota_blocks_acceptance(self):
        self.users.resolve_actor.return_value = Actor(3, Role.EMPLOYER)
        self.repo.count_accepted.return_value = 1
        self.assert_error("QUOTA_FULL", lambda: (
            self.service.decide_application("owner", 11, "accept")
        ))
        self.repo.transition_pending.assert_not_called()

    def test_rejection_reason_valid_boundaries_are_trimmed(self):
        self.users.resolve_actor.return_value = Actor(3, Role.EMPLOYER)
        for length in (1, 500):
            with self.subTest(length=length):
                reason = "字" * length
                rejected = replace(
                    self.pending, status=ApplicationStatus.REJECTED,
                    processed_at=self.stamp, decision_reason=reason,
                )
                self.repo.read_application.side_effect = [
                    self.pending, rejected
                ]
                result = self.service.decide_application(
                    "owner", 11, "reject", " " + reason + " "
                )
                self.assertEqual(reason, result.decision_reason)
                self.repo.transition_pending.assert_called_with(
                    sentinel.tx, 11, ApplicationStatus.REJECTED,
                    self.stamp, reason,
                )
        self.repo.count_accepted.assert_not_called()

    def test_invalid_rejection_reasons_never_update(self):
        self.users.resolve_actor.return_value = Actor(3, Role.EMPLOYER)
        for reason in (None, "", " \t\n", "字" * 501, 123):
            with self.subTest(reason=repr(reason)[:20]):
                self.assert_error("INVALID_REASON", lambda: (
                    self.service.decide_application(
                        "owner", 11, "reject", reason
                    )
                ))
        self.repo.transition_pending.assert_not_called()

    def test_admin_cannot_query_application_interface(self):
        self.users.resolve_actor.return_value = Actor(5, Role.ADMIN)
        self.assert_error("FORBIDDEN", lambda: (
            self.service.query_applications("admin")
        ))
        self.repo.list_applications.assert_not_called()

    def test_query_forwards_actor_and_pagination(self):
        self.repo.list_applications.return_value = [self.pending]
        self.assertEqual([self.pending], self.service.query_applications(
            "session", limit=1, offset=2
        ))
        self.repo.list_applications.assert_called_once_with(
            sentinel.tx, self.actor, 1, 2
        )
        self.database.transaction.assert_called_once_with(write=False)

    def test_storage_failure_maps_to_stable_business_error(self):
        cause = sqlite3.OperationalError("injected write failure")
        self.repo.create_application.side_effect = cause
        error = self.assert_error("STORAGE_ERROR", self.submit)
        self.assertIs(cause, error.__cause__)
        self.assertEqual("failure", self.audit.record.call_args.args[5])
        self.assertEqual("STORAGE_ERROR", self.audit.record.call_args.args[6])

    def test_failure_audit_error_preserves_original_rejection(self):
        error = BusinessError("NOT_AUTHENTICATED", "请先登录")
        self.users.resolve_actor.side_effect = error
        self.audit.record.side_effect = sqlite3.OperationalError(
            "injected audit failure"
        )
        with self.assertLogs("campus_jobs.applications", level="WARNING"):
            self.assertIs(error, self.assert_error(
                "NOT_AUTHENTICATED", self.submit
            ))
        self.repo.create_application.assert_not_called()

    def test_deleted_user_is_logged_with_anonymous_actor(self):
        self.users.resolve_actor.side_effect = BusinessError(
            "NOT_AUTHENTICATED", "请先登录"
        )
        self.repo.read_user.return_value = None
        self.assert_error("NOT_AUTHENTICATED", self.submit)
        self.assertIsNone(self.audit.record.call_args.args[1])

    def test_utc_clock_normalizes_before_persistence(self):
        self.now = datetime(2026, 12, 8, 1, tzinfo=timezone.utc)
        self.submit()
        self.repo.create_application.assert_called_once_with(
            sentinel.tx, 1, 1, "2026-12-08 09:00:00"
        )

    def test_naive_clock_is_a_configuration_error(self):
        self.now = self.now.replace(tzinfo=None)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            self.submit()
        self.repo.create_application.assert_not_called()
        self.audit.record.assert_not_called()

    def test_default_business_clock_is_timezone_aware(self):
        now = current_time()
        self.assertIsNotNone(now.utcoffset())
        self.assertEqual(BUSINESS_TIMEZONE, now.tzinfo)
