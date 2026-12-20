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
            email="private@example.invalid",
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

    def test_expired_vacancy_requires_resubmission(self):
        self.post(self.employer, "/actions/save", **self.data)
        rev = self.rev()
        self.app = create_app(
            self.path, lambda: datetime(2030, 1, 2, 10, 0, tzinfo=BUSINESS_TIMEZONE)
        )
        admin = self.login("admin")
        self.assertIn("已过申请截止时间", admin.get("/jobs/1").text)
        self.post(admin, "/actions/review", 400, id=1, decision="approve", revision=rev)
        self.assertEqual(self.rows("SELECT status FROM jobs")[0][0], "pending_review")
        self.assertFalse(self.rows("SELECT * FROM job_reviews"))
        self.post(
            admin,
            "/actions/review",
            id=1,
            decision="reject",
            revision=rev,
            reason="调整日期",
        )
        employer = self.login("publisher")
        self.post(
            employer,
            "/actions/save",
            id=1,
            revision=self.rev(),
            **dict(self.data, deadline="2030-01-02T15:00"),
        )
        self.post(
            admin, "/actions/review", id=1, decision="approve", revision=self.rev()
        )
        self.assertIn("图书整理", self.login("reader").get("/").text)

    def test_forms_allow_retry_without_echoing_password(self):
        c = self.app.test_client()
        c.get("/auth/login")
        html = self.post(
            c, "/auth/login", 400, username="reader", password="mistyped-password"
        )
        self.assertIn("用户名或密码错误", html)
        self.assertIn('value="reader"', html)
        self.assertNotIn("mistyped-password", html)
        self.post(c, "/auth/login", username="reader", password="test-only")
        html = self.post(
            self.employer,
            "/actions/save",
            400,
            **dict(self.data, deadline="2020-01-01T09:00"),
        )
        self.assertIn('value="图书整理"', html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn('value="19.85"', html)
        self.assertFalse(self.rows("SELECT * FROM jobs"))

    def test_filters_survive_navigation_and_limit_rows(self):
        self.publish()
        for n in range(12):
            self.post(
                self.employer,
                "/actions/save",
                **dict(self.data, title=f"晚班{n}", deadline="2030-01-02T18:00"),
            )
        self.assertIn("共 12 个", self.employer.get("/?status=pending_review").text)
        page1 = self.employer.get("/?sort=deadline&pay_unit=hour").text
        self.assertLess(page1.index("图书整理"), page1.index("晚班"))
        self.assertIn("下一页", page1)
        page2 = self.employer.get("/?sort=deadline&pay_unit=hour&page=2").text
        self.assertIn("上一页", page2)
        self.assertNotIn("下一页", page2)
        detail = self.employer.get("/jobs/2?sort=deadline&pay_unit=hour&page=2").text
        self.assertIn("page=2", detail)
        self.assertIn("pay_unit=hour", detail)
        self.assertIn("sort=deadline", detail)
        self.assertNotIn("晚班", self.student.get("/").text)

    def test_profile_return_and_application_filtering(self):
        self.publish()
        self.assertIn("/profile?return_job=1", self.student.get("/jobs/1").text)
        profile = self.post(
            self.student,
            "/actions/profile",
            400,
            display_name="姓名甲",
            phone="abc",
            return_job=1,
        )
        self.assertIn('value="姓名甲"', profile)
        self.assertIn('name="return_job" value="1"', profile)
        detail = self.post(
            self.student,
            "/actions/profile",
            display_name="姓名甲",
            phone="13800000000",
            return_job=1,
        )
        self.assertIn("提交申请", detail)
        self.post(self.student, "/actions/apply", id=1)
        self.assertIn("已投递", self.student.get("/").text)
        self.assertNotIn("图书整理", self.student.get("/?available=1").text)
        self.assertIn(
            "姓名甲", self.employer.get("/applications?q=图书&status=pending").text
        )
        self.assertNotIn(
            "姓名甲", self.employer.get("/applications?status=accepted").text
        )
        self.post(self.student, "/actions/withdraw", id=1)
        self.assertIn("图书整理", self.student.get("/?available=1").text)
        self.post(self.student, "/actions/apply", id=1)
        self.post(self.employer, "/actions/decide", id=1, decision="accept")
        other = self.login("reader2", "student")
        self.assertNotIn("图书整理", other.get("/?available=1").text)
        self.assertIn("已招满", other.get("/").text)

    def test_admin_lists_do_not_offer_empty_next_page(self):
        self.assertNotIn("publisher", self.admin.get("/accounts?q=reader").text)
        with self.db.transaction() as tx:
            total = tx.execute("SELECT count(*) FROM audit_logs").fetchone()[0]
            tx.executemany(
                """INSERT INTO audit_logs(actor_id,action,object_type,object_ref,result,created_at)
                         VALUES(1,'test','user','1','success',?)""",
                [("2030-01-01 00:00:00",)] * (100 - total),
            )
        self.assertNotIn("下一页", self.admin.get("/audit").text)
        self.post(self.admin, "/actions/disable", id=3, reason="资料需复核")
        self.assertIn("下一页", self.admin.get("/audit").text)
        self.assertIn("reader", self.admin.get("/accounts?status=disabled").text)
        self.assertNotIn("reader", self.admin.get("/accounts?status=enabled").text)
        self.assertIn(
            "资料需复核", self.admin.get("/audit?q=disable&status=success").text
        )
        self.assertNotIn("资料需复核", self.admin.get("/audit?status=failure").text)

    def test_pages_omit_launch_details_in_both_modes(self):
        demo = create_app(self.path, demo_mode=True, port=5052)
        regular = create_app(self.path, port=5051)
        for app in (demo, regular):
            client = app.test_client()
            for path in ("/auth/login", "/auth/register", "/"):
                with self.subTest(demo=app.config["DEMO_MODE"], path=path):
                    if path == "/":
                        self.post(client, "/auth/login", username="reader", password="test-only")
                    page = client.get(path)
                    self.assertEqual(page.status_code, 200)
                    self.assertIn("时间均为北京时间", page.text)
                    for hint in ("演示", "临时密码", "启动终端", "demo-hint"):
                        self.assertNotIn(hint, page.text)
        self.assertNotEqual(
            demo.config["SESSION_COOKIE_NAME"], regular.config["SESSION_COOKIE_NAME"]
        )

    def test_last_filtered_page_returns_to_results(self):
        with self.db.transaction() as tx:
            tx.executemany(
                """INSERT INTO users(username,password_hash,role,created_at)
                   VALUES(?, 'fixture', 'student', '2030-01-01 00:00:00')""",
                [(f"row{n}",) for n in range(21)],
            )
        second = self.admin.get("/accounts?q=row&status=enabled&page=2").text
        self.assertIn("row0 · 学生", second)
        result = self.post(
            self.admin,
            "/actions/disable?q=row&status=enabled&page=2",
            id=4,
            reason="资料待核对",
        )
        self.assertIn("账号已停用", result)
        self.assertIn("row20 · 学生", result)
        self.assertNotIn("row0 · 学生", result)
        self.assertNotIn("publisher · 招聘方", result)
        self.assertNotIn("下一页", result)

    def test_stale_application_shows_current_result(self):
        self.publish()
        self.complete()
        self.post(self.student, "/actions/apply", id=1)
        self.post(self.employer, "/actions/decide", id=1, decision="accept")
        stale = self.post(self.student, "/actions/withdraw", 400, id=1)
        self.assertIn("当前申请状态为已录用", stale)
        self.assertIn("查看最新申请", stale)
        self.assertEqual("accepted", self.rows("SELECT status FROM applications")[0][0])

    def test_review_keeps_queue_filters(self):
        self.post(self.employer, "/actions/save", **self.data)
        result = self.post(
            self.admin,
            "/actions/review?status=pending_review&sort=deadline",
            id=1,
            decision="approve",
            revision=self.rev(),
        )
        self.assertIn('href="/?status=pending_review&amp;sort=deadline"', result)

    def test_student_profile_optional_fields_and_contacts(self):
        self.publish()
        self.post(
            self.student,
            "/actions/profile",
            display_name=" 林同学 ",
            phone="13800000000",
            email=" lin@example.invalid ",
            organization="示例大学",
            department="计算机学院",
            major="软件工程",
            grade="大三",
            position="不适用的职务",
        )
        profile = self.student.get("/profile").text
        for value in (
            "林同学",
            "示例大学",
            "软件工程",
            "大三",
            "lin@example.invalid",
            "13800000000",
        ):
            self.assertIn(f'value="{value}"', profile)
        self.assertNotIn('name="position"', profile)
        self.post(self.student, "/actions/apply", id=1)
        panel = self.employer.get("/applications").text
        for value in ("林同学", "13800000000", "lin@example.invalid"):
            self.assertIn(value, panel)
        for value in ("示例大学", "计算机学院", "软件工程", "大三"):
            self.assertNotIn(value, panel)
        self.post(
            self.student, "/actions/profile", display_name="林同学", email="new@example.invalid"
        )
        row = self.rows(
            "SELECT contact,phone,organization,major,grade,position FROM users WHERE id=3"
        )[0]
        self.assertEqual(tuple(row), ("new@example.invalid", None, None, None, None, None))
        self.assertNotIn("13800000000", self.employer.get("/applications").text)
        self.assertNotIn("new@example.invalid", self.admin.get("/audit").text)

    def test_invalid_profile_preserves_previous_data_and_input(self):
        self.complete()
        for data in (
            {"phone": "", "email": "  "},
            {"phone": "12800000000"},
            {"phone": "1234567890"},
            {"email": "bad@address"},
            {"email": "a..b@example.org"},
            {"major": "课" * 51, "phone": "13800000000"},
            {"phone": "13800000000", "email": "wrong"},
        ):
            with self.subTest(data=data):
                page = self.post(self.student, "/actions/profile", 400, display_name="测试", **data)
                self.assertIn('value="测试"', page)
                self.assertIn('role="alert"', page)
        self.post(self.student, "/actions/profile", 400, display_name="  ", phone="13800000000")
        row = self.rows("SELECT display_name,email,phone FROM users WHERE id=3")[0]
        self.assertEqual(tuple(row), ("学生甲", "private@example.invalid", None))

    def test_organization_is_separate_from_private_employer_contact(self):
        page = self.post(
            self.employer,
            "/actions/profile",
            display_name="赵老师",
            organization="图书馆服务中心",
            position="主管",
            department="读者部",
            email="contact@example.invalid",
            phone="13900000000",
        )
        self.assertIn('value="主管"', page)
        self.assertNotIn('name="grade"', page)
        self.publish()
        for url in ("/", "/jobs/1"):
            html = self.student.get(url).text
            self.assertIn("图书馆服务中心", html)
            for value in ("赵老师", "13900000000", "contact@example.invalid"):
                self.assertNotIn(value, html)
        review = self.admin.get("/jobs/1").text
        for value in ("图书馆服务中心", "赵老师", "13900000000", "contact@example.invalid"):
            self.assertIn(value, review)
        self.assertIn("赵老师", self.admin.get("/accounts?q=服务中心").text)
        self.post(self.employer, "/actions/profile", display_name="赵老师", phone="13900000000")
        self.assertIn("publisher", self.student.get("/jobs/1").text)
        self.assertNotIn("赵老师", self.student.get("/jobs/1").text)

    def test_admin_profile_and_restore(self):
        self.post(
            self.admin,
            "/actions/profile",
            display_name="王老师",
            organization="学工处",
            department="就业中心",
            position="主任",
            phone="13900000000",
        )
        backup = self.path.with_name("backup.db")
        snapshot(self.path, backup)
        self.app = create_app(backup)
        profile = self.login("admin").get("/profile").text
        for value in ("王老师", "学工处", "就业中心", "主任", "13900000000"):
            self.assertIn(f'value="{value}"', profile)
        self.assertNotIn('name="major"', profile)

    def test_legacy_profiles_survive_upgrade_and_restart(self):
        import sqlite3
        import campus_jobs.database as database_module

        path = self.path.with_name("legacy.db")
        connection = sqlite3.connect(path)
        try:
            schema = Path(database_module.__file__).with_name("schema.sql")
            connection.executescript(schema.read_text())
            connection.executemany(
                """INSERT INTO users
                (username,role,display_name,contact,created_at,password_hash)
                VALUES (?, 'student', ?, ?, '2030-01-01 00:00:00', 'test-fixture')""",
                [
                    ("first", "甲", "13800000000"),
                    ("second", "乙", "old@example.invalid"),
                    ("third", "丙", "办公室分机123"),
                ],
            )
            connection.commit()
        finally:
            connection.close()
        create_app(path)
        create_app(path)
        with Database(path).transaction(write=False) as tx:
            rows = tx.execute("SELECT display_name,phone,email,contact FROM users ORDER BY id")
            self.assertEqual(
                [tuple(r) for r in rows],
                [
                    ("甲", "13800000000", None, "13800000000"),
                    ("乙", None, "old@example.invalid", "old@example.invalid"),
                    ("丙", None, None, "办公室分机123"),
                ],
            )
