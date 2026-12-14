"""Exercise actual forms with Chrome and WebKit on a disposable server."""

import secrets
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from campus_jobs.cli import demo
from campus_jobs.database import Database
from campus_jobs.web import create_app


def check_appeals(admin, student, base, password):
    """Use a fresh browser login for the same user after their account is disabled."""
    student.get_by_role("button", name="退出").click()
    admin.get_by_role("link", name="账号管理").click()
    account = admin.locator("article").filter(has_text="student")
    account.locator("summary").click()
    account.locator("[name=reason]").fill("请核实资料")
    account.get_by_role("button", name="确认停用").click()

    def login():
        student.locator("[name=username]").fill("student")
        student.locator("[name=password]").fill(password)
        student.get_by_role("button", name="登录").click()

    def submit(text):
        student.locator("[name=reason]").fill(text)
        student.get_by_role("button", name="提交申诉").click()
        assert "待审核" in student.locator("main").inner_text()
        admin.goto(base + "/appeals")
        assert text in admin.locator("article").inner_text()

    login()
    assert "账号已停用" in student.locator("main").inner_text()
    student.get_by_role("link", name="立即申诉").click()
    submit("请复核我的资料")
    admin.locator("[name=reply]").fill("请补充说明")
    admin.get_by_role("button", name="驳回申诉").click()
    student.get_by_role("link", name="刷新进度").click()
    assert "请补充说明" in student.locator("main").inner_text()
    student.set_viewport_size({"width": 390, "height": 844})
    assert student.evaluate("document.documentElement.scrollWidth<=innerWidth")
    submit("已补充资料，请再次核实")
    admin.get_by_role("button", name="通过并解除停用").click()
    admin.get_by_role("link", name="处理记录").click()
    assert admin.locator("article").count() == 2
    student.get_by_role("link", name="刷新进度").click()
    assert "账号已恢复" in student.locator("main").inner_text()
    login()
    student.get_by_role("link", name="我的申请").click()
    assert "已录用" in student.locator("main").inner_text()


def exercise(engine, name):
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "test.db")
        db.initialize()
        password = secrets.token_urlsafe(12)
        demo(db, password)
        server = make_server("127.0.0.1", 0, create_app(db.path), threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        browser = engine.launch(**({"channel": "chrome"} if name == "Chrome" else {}))
        try:
            pages = {}
            for role in ("employer", "admin", "student"):
                page = browser.new_page(viewport={"width": 1360, "height": 920})
                page.set_default_timeout(6000)
                page.goto(base)
                page.locator("[name=username]").fill(role)
                page.locator("[name=password]").fill(password)
                page.get_by_role("button", name="登录").click()
                pages[role] = page
            e, a, s = [pages[k] for k in ("employer", "admin", "student")]

            def shot(page, key):
                if name == "Chrome":
                    path = Path("docs/images") / (key + ".png")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(path))

            shot(s, "jobs")
            s.set_viewport_size({"width": 390, "height": 844})
            assert s.evaluate("document.documentElement.scrollWidth<=innerWidth")
            s.set_viewport_size({"width": 1360, "height": 920})
            e.goto(base + "/publish")
            for k, v in dict(
                title="校园摄影助理",
                location="校史馆",
                content="整理活动照片并协助展览布置",
                wage="25",
                deadline="2099-01-01T10:00",
                starts_at="2099-01-02T10:00",
                ends_at="2099-01-02T12:00",
            ).items():
                e.locator(f"[name={k}]").fill(v)
            e.get_by_text("提交审核", exact=True).click()
            url = e.url
            a.goto(url)
            shot(a, "review")
            a.get_by_role("button", name="审核通过").click()
            s.goto(base)
            s.locator("[name=title]").fill("摄影")
            s.get_by_role("button", name="筛选").click()
            s.get_by_text("校园摄影助理", exact=True).click()
            s.get_by_role("button", name="提交申请").click()
            s.get_by_role("button", name="撤回申请").click()
            s.goto(url)
            s.get_by_role("button", name="提交申请").click()
            e.goto(base + "/applications")
            e.get_by_role("button", name="录用", exact=True).click()
            assert "已录用" in e.locator("main").inner_text()
            s.goto(base + "/applications")
            assert "已招满" in s.locator("main").inner_text()
            assert s.locator(".tag").inner_text() == "已录用"
            shot(s, "result")
            a.goto(base + "/audit")
            assert "decide_application" in a.locator("main").inner_text()
            check_appeals(a, s, base, password)
            print(
                name,
                browser.version,
                "PASS: publish, review, search, apply, withdraw, reapply, accept, audit, mobile width, disable, appeal, reject, resubmit, restore, relogin",
            )
        finally:
            browser.close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        exercise(pw.chromium, "Chrome")
        exercise(pw.webkit, "WebKit")
