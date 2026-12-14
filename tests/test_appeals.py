"""Account appeals through the same forms used by a disabled user and a reviewer."""

import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from campus_jobs.applications import BUSINESS_TIMEZONE
from campus_jobs.cli import snapshot
from campus_jobs.database import Database
from campus_jobs.management import create_user
from campus_jobs.web import create_app


class AppealTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite3"
        self.db = Database(self.path)
        self.db.initialize()
        self.now = datetime(2030, 1, 1, tzinfo=BUSINESS_TIMEZONE)
        self.app = create_app(self.path, lambda: self.now)
        self.app.testing = True
        with self.db.transaction() as tx:
            for role in ("admin", "student", "employer"):
                create_user(
                    tx, role, "test-only", role, "2030-01-01 00:00:00", admin=role == "admin"
                )
        self.admin = self.login("admin")
        self.disable()

    def post(self, client, path, expected=200, **form):
        with client.session_transaction() as session:
            form["csrf"] = session["csrf"]
        r = client.post(path, data=form, follow_redirects=True)
        self.assertEqual(r.status_code, expected, r.text[:500])
        return r.text

    def login(self, name):
        client = self.app.test_client()
        client.get("/auth/login")
        self.post(client, "/auth/login", username=name, password="test-only")
        return client

    def disable(self):
        self.post(self.admin, "/actions/disable", id=2, reason="请核实资料")

    def disabled(self):
        client = self.app.test_client()
        client.get("/auth/login")
        text = self.post(client, "/auth/login", 403, username="student", password="test-only")
        self.assertIn("账号已停用", text)
        self.assertIn("请核实资料", text)
        return client, text

    def decide(self, decision, expected=200, appeal_id=1, reply=""):
        return self.post(
            self.admin,
            "/actions/review-appeal",
            expected,
            id=appeal_id,
            decision=decision,
            reply=reply,
        )

    def test_submit_review_and_relogin(self):
        c, text = self.disabled()
        self.assertIn("立即申诉", text)
        self.assertIn("提交申诉", c.get("/appeal").text)
        self.assertIn("待审核", self.post(c, "/appeal", reason="请重新核实"))
        self.assertIn("请重新核实", self.admin.get("/appeals").text)
        self.assertIn("待审核", self.disabled()[1])
        self.assertIn("账号已恢复", self.decide("approve"))
        self.assertIn("请重新登录", c.get("/appeal", follow_redirects=True).text)
        self.assertIn("岗位大厅", self.login("student").get("/").text)
        self.assertIn("已解除停用", self.admin.get("/appeals?view=history").text)
        self.decide("reject", 400, reply="重复处理")
        log = self.admin.get("/audit").text
        self.assertIn("submit_appeal", log)
        self.assertIn("approve_appeal", log)
        self.assertNotIn("请重新核实", log)

    def test_reject_requires_reply_and_allows_new_submission(self):
        c, _ = self.disabled()
        self.post(c, "/appeal", reason="首次申诉")
        self.decide("reject", 400, reply=" ")
        self.decide("unknown", 400)
        self.decide("reject", reply="请说明变动原因")
        c, text = self.disabled()
        self.assertIn("重新申诉", text)
        self.assertIn("请说明变动原因", text)
        self.post(c, "/appeal", reason="补充说明")
        self.assertIn("补充说明", self.admin.get("/appeals").text)
        self.decide("approve", appeal_id=2)
        history = self.admin.get("/appeals?view=history").text
        self.assertIn("请说明变动原因", history)
        self.assertIn("补充说明", history)

    def test_fields_pending_and_permissions(self):
        c, _ = self.disabled()
        for reason in (" ", "字" * 501):
            self.post(c, "/appeal", 400, reason=reason)
        self.assertEqual(c.post("/appeal", data={"reason": "说明"}).status_code, 403)
        self.post(c, "/appeal", reason="本人申诉")
        self.post(c, "/appeal", 400, reason="重复")
        self.assertEqual(c.get("/applications").status_code, 302)
        self.post(c, "/actions/apply", 401, id=1)
        self.post(c, "/actions/review-appeal", 401, id=1, decision="approve")
        other = self.login("employer")
        self.assertEqual(other.get("/appeals").status_code, 403)
        self.post(other, "/actions/review-appeal", 403, id=1, decision="approve")
        self.post(other, "/appeal", 403, reason="申诉")
        with self.db.transaction(write=False) as tx:
            self.assertEqual(
                [tuple(r) for r in tx.execute("SELECT user_id,status FROM account_appeals")],
                [(2, "pending")],
            )

    def test_wrong_password_and_expired_page(self):
        c = self.app.test_client()
        c.get("/auth/login")
        text = self.post(c, "/auth/login", 400, username="student", password="not-the-password")
        self.assertNotIn("停用", text)
        self.assertNotIn("立即申诉", text)
        self.post(c, "/appeal", 403, reason="说明")
        c, _ = self.disabled()
        self.now += timedelta(minutes=15)
        self.post(c, "/appeal", 403, reason="说明")
        self.assertIn("立即申诉", self.disabled()[1])

    def test_suspension_resets_access_without_reviving_old_logins(self):
        c, _ = self.disabled()
        self.post(c, "/appeal", reason="第一次")
        self.decide("approve")
        prior = self.login("student")
        second = self.login("student")
        self.disable()
        self.assertIn("立即申诉", prior.get("/").text)
        self.post(c, "/appeal", 403, reason="上一轮的旧页面")
        self.post(prior, "/appeal", reason="本次")
        self.decide("approve", appeal_id=2)
        self.assertEqual(second.get("/applications").status_code, 302)
        self.assertIn("岗位大厅", self.login("student").get("/").text)

    def test_existing_database_upgrade_and_snapshot(self):
        # Model the five-table 1.0 schema with an existing suspension.
        with self.db.transaction() as tx:
            tx.execute("DROP TABLE account_appeals")
        self.app = create_app(self.path)
        c, _ = self.disabled()
        self.post(c, "/appeal", reason="升级前已停用")
        backup = self.path.with_name("backup.sqlite3")
        self.assertEqual(snapshot(self.path, backup)["account_appeals"], 1)
        self.app = create_app(backup)
        self.admin = self.login("admin")
        self.assertIn("升级前已停用", self.admin.get("/appeals").text)
        self.decide("approve")
        self.assertIn("岗位大厅", self.login("student").get("/").text)

    def test_approval_rolls_back_on_audit_failure(self):
        c, _ = self.disabled()
        self.post(c, "/appeal", reason="申请恢复")
        with self.db.transaction() as tx:
            tx.execute("""CREATE TRIGGER fail_review BEFORE INSERT ON audit_logs
                          WHEN NEW.action='approve_appeal'
                          BEGIN SELECT RAISE(ABORT,'test'); END""")
        self.decide("approve", 503)
        self.assertIn("待审核", self.disabled()[1])
        self.assertIn("申请恢复", self.admin.get("/appeals").text)

    def test_employer_reinstatement_does_not_reopen_closed_jobs(self):
        from campus_jobs.management import review, revision, save_job

        with self.db.transaction() as tx:
            stamp = "2030-01-01 00:00:00"
            jid = save_job(
                tx,
                3,
                dict(
                    title="图书整理",
                    location="图书馆",
                    content="整理资料",
                    wage="25",
                    pay_unit="hour",
                    headcount="1",
                    deadline="2030-01-02T10:00",
                    starts_at="2030-01-03T10:00",
                    ends_at="2030-01-03T12:00",
                ),
                stamp,
            )
            job = tx.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
            review(tx, 1, job, dict(decision="approve", revision=revision(job)), stamp)
        employer = self.login("employer")
        self.post(self.admin, "/actions/disable", id=3, reason="检查招聘资料")
        self.assertIn("立即申诉", employer.get("/").text)
        self.post(employer, "/appeal", reason="已核实")
        self.decide("approve")
        self.assertIn("已关闭", self.login("employer").get("/").text)
