"""HTTP acceptance against fresh SQLite databases."""

import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from campus_jobs.applications import BUSINESS_TIMEZONE
from campus_jobs.cli import snapshot
from campus_jobs.database import Database
from campus_jobs.management import create_user, revision
from campus_jobs.web import create_app


class WebTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "app.db"
        self.db = Database(self.path)
        self.db.initialize()
        self.app = create_app(
            self.path, lambda: datetime(2030, 1, 1, tzinfo=BUSINESS_TIMEZONE)
        )
        self.app.testing = True
        with self.db.transaction() as tx:
            create_user(
                tx, "admin", "test-only", "admin", "2030-01-01 00:00:00", admin=True
            )
        self.admin = self.login("admin")
        self.employer = self.login("publisher", "employer")
        self.student = self.login("reader", "student")
        self.data = dict(
            title="图书整理",
            location="东区",
            content="<script>alert(1)</script>",
            wage="19.85",
            headcount="1",
            pay_unit="hour",
            deadline="2030-01-02T10:00",
            starts_at="2030-01-03T11:00",
            ends_at="2030-01-03T15:00",
        )

    def post(self, c, path, status=200, **data):
        with c.session_transaction() as s:
            data["csrf"] = s["csrf"]
        r = c.post(path, data=data, follow_redirects=True)
        self.assertEqual(status, r.status_code, r.get_data(as_text=True)[:400])
        return r.get_data(as_text=True)

    def login(self, name, role=None):
        c = self.app.test_client()
        c.get("/auth/login")
        credentials = dict(username=name, password="test-only")
        if role:
            self.post(c, "/auth/register", role=role, **credentials)
        self.post(c, "/auth/login", **credentials)
        return c

    def rows(self, sql):
        with self.db.transaction(write=False) as tx:
            return tx.execute(sql).fetchall()

    def rev(self):
        return revision(self.rows("SELECT * FROM jobs")[0])

    def publish(self):
        self.post(self.employer, "/actions/save", **self.data)
        self.post(
            self.admin, "/actions/review", id=1, revision=self.rev(), decision="approve"
        )

    def complete(self):
        self.post(
            self.student,
            "/actions/profile",
            display_name="学生甲",
            contact="private@example.invalid",
        )

    def test_review_revision_visibility_and_search(self):
        self.post(self.employer, "/actions/save", **self.data)
        self.assertEqual(403, self.student.get("/jobs/1").status_code)
        old = self.rev()
        self.post(
            self.admin, "/actions/review", 400, id=1, revision=old, decision="reject"
        )
        self.post(
            self.admin,
            "/actions/review",
            id=1,
            revision=old,
            decision="reject",
            reason="补充地点",
        )
        self.assertIn("补充地点", self.employer.get("/jobs/1").text)
        self.post(
            self.employer,
            "/actions/save",
            id=1,
            revision=self.rev(),
            **dict(self.data, location="东区一楼"),
        )
        self.post(
            self.admin, "/actions/review", 400, id=1, revision=old, decision="approve"
        )
        self.post(
            self.admin, "/actions/review", id=1, revision=self.rev(), decision="approve"
        )
        self.assertEqual(2, len(self.rows("SELECT * FROM job_reviews")))
        self.assertIn(
            "图书整理",
            self.student.get(
                "/",
                query_string=dict(id=1, title="图书", location="一楼", pay_unit="hour"),
            ).text,
        )
        self.assertNotIn("图书整理", self.student.get("/?pay_unit=day").text)
        self.assertNotIn("<script>alert", self.student.get("/jobs/1").text)

    def test_application_history_quota_and_privacy(self):
        self.publish()
        self.post(self.student, "/actions/apply", 400, id=1)
        self.complete()
        self.post(self.student, "/actions/apply", id=1)
        self.post(self.student, "/actions/apply", 400, id=1)
        self.post(self.student, "/actions/withdraw", id=1)
        self.post(self.student, "/actions/apply", id=1)
        self.assertIn(
            "private@example.invalid", self.employer.get("/applications").text
        )
        other = self.login("other", "employer")
        self.assertNotIn("private@example.invalid", other.get("/applications").text)
        self.post(other, "/actions/decide", 403, id=1, decision="accept")
        self.post(self.employer, "/actions/decide", id=1, decision="accept")
        self.assertIn("已录用", self.student.get("/applications").text)
        self.assertIn("已招满", self.student.get("/jobs/1").text)
        self.assertNotIn("提交申请", self.student.get("/jobs/1").text)
        self.assertEqual(1, len(self.rows("SELECT * FROM applications")))

    def test_disable_closes_jobs_and_preserves_history(self):
        self.publish()
        self.complete()
        self.post(self.student, "/actions/apply", id=1)
        self.post(self.admin, "/actions/disable", id=2, reason="暂停招聘")
        self.assertEqual(403, self.employer.get("/applications").status_code)
        self.assertIn("已关闭", self.student.get("/applications").text)
        self.assertNotIn("图书整理", self.student.get("/").text)
        self.assertIn("暂停招聘", self.student.get("/jobs/1").text)
        self.assertIn("owner_disabled", self.admin.get("/audit").text)

    def test_auth_csrf_and_denials(self):
        c = self.app.test_client()
        c.get("/auth/login")
        self.post(
            c,
            "/auth/register",
            403,
            username="intruder",
            password="test-only",
            role="admin",
        )
        self.post(c, "/auth/login", 400, username="admin", password="wrong-secret")
        self.assertEqual(
            403, self.student.post("/actions/profile", data={}).status_code
        )
        self.assertEqual(403, self.student.get("/audit").status_code)
        self.post(self.student, "/actions/disable", 403, id=2, reason="越权")
        self.assertNotIn("wrong-secret", self.admin.get("/audit").text)
        self.assertIn("LOGIN_FAILED", self.admin.get("/audit").text)
        self.assertNotEqual(
            "test-only", self.rows("SELECT password_hash FROM users")[0][0]
        )
        self.post(self.student, "/logout")
        self.assertEqual(302, self.student.get("/profile").status_code)

    def test_validation_and_closure(self):
        for change in [
            dict(wage="-1"),
            dict(wage="1.999"),
            dict(headcount="0"),
            dict(deadline="2029-01-01T00:00"),
        ]:
            self.post(self.employer, "/actions/save", 400, **dict(self.data, **change))
        self.assertFalse(self.rows("SELECT * FROM jobs"))
        self.publish()
        self.complete()
        self.post(self.student, "/actions/apply", id=1)
        self.post(self.employer, "/actions/close", id=1, reason="结束")
        self.post(self.employer, "/actions/close", id=1, reason="重复")
        self.post(
            self.employer, "/actions/decide", id=1, decision="reject", reason="时间不符"
        )
        self.assertIn("时间不符", self.student.get("/applications").text)
        self.assertEqual("结束", self.rows("SELECT close_reason FROM jobs")[0][0])

    def test_snapshot_restore_and_restart(self):
        self.publish()
        self.complete()
        self.post(self.student, "/actions/apply", id=1)
        backup = self.path.with_name("backup.db")
        restored = self.path.with_name("restored.db")
        counts = snapshot(self.path, backup)
        self.post(self.student, "/actions/withdraw", id=1)
        self.assertEqual(counts, snapshot(backup, restored))
        with self.assertRaises(FileExistsError):
            snapshot(backup, self.path)
        with Database(restored).transaction(write=False) as tx:
            self.assertEqual(
                "pending", tx.execute("SELECT status FROM applications").fetchone()[0]
            )
            self.assertTrue(
                tx.execute(
                    "SELECT 1 FROM audit_logs WHERE action='submit_application'"
                ).fetchone()
            )
        self.app = create_app(restored)
        self.assertIn("待处理", self.login("reader").get("/applications").text)
