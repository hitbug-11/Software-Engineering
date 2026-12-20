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


def check_motion(page):
    """Check the moving artwork, persistent preference and live OS override."""
    toggle = page.get_by_role("button", name="页面动效")
    page.emulate_media(reduced_motion="no-preference")
    toggle.wait_for()
    wave = page.locator(".tide-front")
    start = wave.evaluate("el => getComputedStyle(el).transform")
    page.wait_for_function(
        "first => getComputedStyle(document.querySelector('.tide-front')).transform !== first",
        arg=start,
    )
    assert toggle.get_attribute("aria-pressed") == "true"
    toggle.click()
    assert toggle.get_attribute("aria-pressed") == "false"
    page.wait_for_function("() => document.getAnimations().length === 0", timeout=1500)
    page.reload()
    assert toggle.get_attribute("aria-pressed") == "false"
    assert wave.evaluate("el => getComputedStyle(el).animationName") == "none"
    toggle.click()
    assert wave.evaluate("el => getComputedStyle(el).animationName") == "flow"
    page.emulate_media(reduced_motion="reduce")
    toggle.wait_for(state="hidden")
    page.wait_for_function("() => document.getAnimations().length === 0", timeout=1500)
    page.emulate_media(reduced_motion="no-preference")
    toggle.wait_for()
    assert toggle.get_attribute("aria-pressed") == "true"


def check_layout(browser, base, password):
    """Measure the full document, allowing scroll within individual tables."""
    widths = (1390, 1024, 768, 430, 390, 360, 320)
    views = {
        "student": {"/": "student", "/jobs/1": "detail", "/applications": "result"},
        "employer": {"/": "employer", "/publish": "publish", "/applications": "applications"},
        "admin": {"/": "admin", "/accounts": "accounts", "/audit": "audit", "/appeals": "appeals"},
    }

    def measure(page, label):
        for width in widths:
            page.set_viewport_size({"width": width, "height": 844})
            page.evaluate("() => new Promise(r => requestAnimationFrame(r))")
            actual = page.evaluate("document.documentElement.scrollWidth")
            print(label, width, actual)
            assert actual == width, (label, width, actual)
            if label in ("student", "employer", "admin"):
                search = page.get_by_role("button", name="筛选", exact=True)
                assert search.bounding_box()["height"] < 50, (label, width, "wrapped button")

    for role, paths in views.items():
        page = browser.new_page()
        page.set_default_timeout(6000)
        try:
            if role == "student":
                for mode in ("login", "register"):
                    page.goto(base + "/auth/" + mode)
                    measure(page, mode)
            page.goto(base + "/auth/login")
            page.locator("[name=username]").fill(role)
            page.locator("[name=password]").fill(password)
            page.get_by_role("button", name="登录").click()
            page.locator(".identity").wait_for()
            page.goto(base + "/profile")
            measure(page, role + "-profile")
            for path, label in paths.items():
                response = page.goto(base + path)
                assert response.ok and page.url == base + path, (label, page.url)
                measure(page, label)
        finally:
            page.close()


def exercise(engine, name):
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "test.db")
        db.initialize()
        password = secrets.token_urlsafe(12)
        demo(db, password)
        server = make_server("127.0.0.1", 0, create_app(db.path, demo_mode=True), threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        browser = engine.launch(**({"channel": "chrome"} if name == "Chrome" else {}))
        try:
            pages = {}
            errors = []

            def shot(page, key):
                if name == "Chrome":
                    path = Path("docs/images/v1.4") / (key + ".png")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    # Match the viewport to desktop content so the fixed scenery
                    # also fills the bottom of a long full-page screenshot.
                    size = page.viewport_size
                    height = page.evaluate("document.documentElement.scrollHeight")
                    desktop = size["width"] > 700
                    if desktop:
                        page.set_viewport_size({**size, "height": height})
                    try:
                        page.evaluate(
                            "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
                        )
                        page.screenshot(path=str(path), full_page=desktop, animations="disabled")
                    finally:
                        if desktop:
                            page.set_viewport_size(size)

            for role in ("employer", "admin", "student"):
                page = browser.new_page(viewport={"width": 1360, "height": 920})
                page.set_default_timeout(6000)
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(base)
                if role == "student":
                    check_motion(page)
                    shot(page, "login")
                    page.get_by_role("button", name="显示密码").click()
                    assert page.locator("#password").get_attribute("type") == "text"
                    page.get_by_role("button", name="隐藏密码").click()
                    page.locator("[name=username]").fill(role)
                    page.locator("[name=password]").fill("mistyped-password")
                    page.get_by_role("button", name="登录").click()
                    assert "用户名或密码错误" in page.locator("main").inner_text()
                    assert page.locator("#password").input_value() == ""
                page.locator("[name=username]").fill(role)
                page.locator("[name=password]").fill(password)
                page.get_by_role("button", name="登录").click()
                pages[role] = page
            e, a, s = [pages[k] for k in ("employer", "admin", "student")]

            for role, page in pages.items():
                page.locator(".identity").click()
                assert page.locator("[name=display_name]").input_value()
                assert page.locator("[name=organization]").input_value()
                assert page.locator("[name=email]").input_value() == role + "@example.invalid"
                assert page.locator("[name=major]").count() == (role == "student")
                shot(page, role + "-profile")
                if role == "student":
                    page.set_viewport_size({"width": 390, "height": 1100})
                    shot(page, "student-mobile")
                    page.locator("[name=email]").fill("")
                    page.get_by_role("button", name="保存资料").click()
                    assert page.locator("[name=phone]").evaluate("el => !el.validity.valid")
                    page.locator("[name=phone]").fill("13800000000")
                    page.get_by_role("button", name="保存资料").click()
                    assert "个人资料已保存" in page.locator("main").inner_text()
                    page.reload()
                    assert page.locator("[name=phone]").input_value() == "13800000000"
                    assert not page.locator("[name=email]").input_value()
                    page.locator("[name=phone]").fill("")
                    page.locator("[name=email]").fill("student@example.invalid")
                    page.get_by_role("button", name="保存资料").click()
                    assert "个人资料已保存" in page.locator("main").inner_text()
                    page.set_viewport_size({"width": 1360, "height": 920})
                page.goto(base)
            assert "图书馆读者服务部" in s.locator("main").inner_text()
            assert "周老师" not in s.locator("main").inner_text()
            shot(s, "jobs")
            for page in (e, a, s):
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            shot(s, "mobile")
            last = s.locator(".job").last
            last.scroll_into_view_if_needed()
            assert s.evaluate("window.scrollY > 0")
            assert last.evaluate("el => el.getBoundingClientRect().bottom <= innerHeight + 1")
            assert s.locator("header").count() == 1
            s.evaluate("window.scrollTo(0, 0)")
            s.get_by_role("button", name="更多条件").click()
            s.locator("[name=location]").fill("图书馆")
            s.get_by_role("button", name="筛选", exact=True).click()
            s.get_by_text("图书整理助理", exact=True).click()
            s.get_by_text("返回岗位列表", exact=False).click()
            assert s.locator("[name=location]").input_value() == "图书馆"
            s.get_by_text("重置", exact=True).click()
            for page in (e, a, s):
                page.set_viewport_size({"width": 1360, "height": 920})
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
            a.goto(base + "/?status=pending_review&sort=deadline")
            a.get_by_text("校园摄影助理", exact=True).click()
            shot(a, "review")
            a.get_by_role("button", name="审核通过").click()
            a.get_by_text("返回岗位列表", exact=False).click()
            assert a.locator("[name=status]").input_value() == "pending_review"
            assert a.get_by_text("截止时间", exact=True).get_attribute("aria-current") == "page"
            assert "校园摄影助理" not in a.locator("main").inner_text()
            s.goto(base)
            s.locator("[name=title]").fill("摄影")
            s.get_by_role("button", name="筛选").click()
            s.get_by_text("校园摄影助理", exact=True).click()
            s.get_by_role("button", name="提交申请").click()
            s.goto(base + "/?available=1")
            assert "校园摄影助理" not in s.locator("main").inner_text()
            s.goto(base + "/applications")
            s.get_by_role("button", name="撤回申请").click()
            s.goto(url)
            s.get_by_role("button", name="提交申请").click()
            e.goto(base + "/applications")
            e.locator("[name=status]").select_option("pending")
            e.get_by_role("button", name="筛选", exact=True).click()
            e.get_by_role("button", name="录用", exact=True).click()
            assert not e.locator("article").count()
            e.get_by_role("link", name="重置").click()
            assert "已录用" in e.locator("main").inner_text()
            s.goto(base + "/applications")
            assert "已招满" in s.locator("main").inner_text()
            assert s.locator(".tag").inner_text() == "已录用"
            shot(s, "result")
            a.goto(base + "/audit")
            assert "decide_application" in a.locator("main").inner_text()
            check_appeals(a, s, base, password)
            if name == "Chrome":
                check_layout(browser, base, password)
            assert not errors, errors
            print(
                name,
                browser.version,
                "PASS: moving backdrop, motion preference, reduced motion, role profiles, optional fields, phone and email, login retry, mobile search, back filters, availability, application filters, publish, review queue, search, apply, withdraw, reapply, accept, audit, mobile width, disable, appeal, reject, resubmit, restore, relogin",
            )
        finally:
            browser.close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        exercise(pw.chromium, "Chrome")
        exercise(pw.webkit, "WebKit")
