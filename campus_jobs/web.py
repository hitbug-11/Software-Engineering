"""Local browser interface and request-level authorization."""

import secrets
import sqlite3

from flask import Flask, flash, g, redirect, render_template, request, session, url_for

from . import appeals
from . import management as m
from .applications import BUSINESS_TIMEZONE, current_time
from .bootstrap import build_service
from .database import Database
from .listings import JOBS, job_listing, panel_rows
from .models import BusinessError
from .users import SessionStore

LABELS = dict(
    student="学生",
    employer="招聘方",
    admin="管理员",
    pending_review="待审核",
    approved="已通过",
    closed="已关闭",
    rejected="已拒绝",
    pending="待处理",
    accepted="已录用",
    withdrawn="已撤回",
    hour="小时",
    day="天",
    success="成功",
    failure="失败",
    approve="通过",
    reject="驳回",
)


def number(raw):
    value = str(raw)
    m.require(
        value.isascii()
        and value.isdigit()
        and len(value) <= 19
        and 0 < int(value) < 2**63,
        "编号无效",
    )
    return int(value)


def create_app(path, clock=current_time, *, demo_mode=False, port=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=secrets.token_bytes(32),
        SESSION_COOKIE_NAME=f"campus_jobs_{port}" if port else "campus_jobs",
        DEMO_MODE=demo_mode,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=65536,
        TRUSTED_HOSTS=["localhost", "127.0.0.1"],
    )
    db = Database(path)
    db.upgrade()
    sessions = SessionStore()
    service = build_service(db, sessions, clock)
    app.jinja_env.globals.update(labels=LABELS, revision=m.revision)

    @app.after_request
    def headers(response):
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            }
        )
        return response

    @app.before_request
    def prepare():
        now = clock().astimezone(BUSINESS_TIMEZONE)
        g.timestamp = now.timestamp()
        g.now = now.strftime("%Y-%m-%d %H:%M:%S")
        g.user = None
        g.ref = "-"
        g.logged = False
        g.actor_id = sessions.user_id(session.get("token"))
        if request.endpoint == "static":
            return
        if request.method == "POST":
            csrf = session.get("csrf")
            m.require(
                csrf
                and secrets.compare_digest(
                    csrf.encode(), request.form.get("csrf", "").encode()
                ),
                "页面已失效，请刷新后重试",
                "FORBIDDEN",
            )
        session.setdefault("csrf", secrets.token_hex(24))
        uid = g.actor_id
        if uid:
            with db.transaction(write=False) as tx:
                g.user = tx.execute(
                    "SELECT id,username,display_name,contact,role,organization,department,"
                    "major,grade,position,phone,email FROM users WHERE id=? AND enabled=1",
                    (uid,),
                ).fetchone()
                if g.user and g.user["role"] == "admin":
                    g.pending_appeals = tx.execute(
                        "SELECT count(*) FROM account_appeals WHERE status='pending'"
                    ).fetchone()[0]
            if not g.user:
                raise BusinessError("ACCOUNT_DISABLED", "账号已停用")
        if not g.user and request.endpoint not in ("auth", "appeal", "static", None):
            if request.method == "GET":
                return redirect(url_for("auth", mode="login"))
            raise BusinessError("NOT_AUTHENTICATED", "请先登录")

    @app.errorhandler(sqlite3.Error)
    def storage(error):
        return render_template(
            "error.html", message="存储操作失败，请检查数据库后重试"
        ), 503

    @app.errorhandler(BusinessError)
    def failure(error):
        if not g.logged:
            try:
                with db.transaction() as tx:
                    params = request.view_args or {}
                    action = (
                        params.get("action")
                        or params.get("mode")
                        or params.get("section")
                        or request.endpoint
                        or "request"
                    )
                    kind = (
                        "job"
                        if action
                        in (
                            "detail",
                            "publish",
                            "save",
                            "review",
                            "close",
                            "apply",
                            "index",
                        )
                        else (
                            "application"
                            if action in ("decide", "withdraw", "applications")
                            else (
                                "session" if action in ("login", "logout") else "user"
                            )
                        )
                    )
                    m.audit(
                        tx,
                        g.actor_id,
                        action,
                        kind,
                        g.ref,
                        error.code,
                        g.now,
                        "failure",
                    )
            except sqlite3.Error:
                return storage(error)
        if error.code == "ACCOUNT_DISABLED" and g.actor_id:
            return disabled_page()
        status = {
            "FORBIDDEN": 403,
            "ACCOUNT_DISABLED": 403,
            "NOT_AUTHENTICATED": 401,
            "JOB_NOT_FOUND": 404,
            "STORAGE_ERROR": 503,
        }.get(error.code, 400)
        message = str(error)
        params = request.view_args or {}
        if request.endpoint == "auth" and error.code in (
            "LOGIN_FAILED",
            "INVALID_INPUT",
        ):
            return render_template(
                "auth.html", mode=params["mode"], error=message
            ), status
        if error.code == "INVALID_INPUT" and params.get("action") == "save":
            return render_template(
                "publish.html", job=g.get("editing"), form=request.form, error=message
            ), status
        if error.code == "INVALID_INPUT" and params.get("action") == "profile":
            return render_template(
                "panel.html",
                section="profile",
                form=request.form,
                error=message,
                return_job=request.form.get("return_job"),
            ), status
        if error.code == "STATE_CONFLICT" and g.user and g.ref.isdigit():
            with db.transaction(write=False) as tx:
                uid, _ = actor(tx)
                row = tx.execute(
                    """SELECT a.status FROM applications a JOIN jobs j ON j.id=a.job_id
                    WHERE a.id=? AND (a.student_id=? OR j.employer_id=?)""",
                    (int(g.ref), uid, uid),
                ).fetchone()
                if row:
                    message += "。当前申请状态为" + LABELS[row["status"]]
        return render_template("error.html", message=message), status

    def actor(tx, *roles):
        user = service.users.resolve_actor(session.get("token"), tx)
        m.require(not roles or user.role.value in roles, "无权执行此操作", "FORBIDDEN")
        return user.id, user.role.value

    def job_by_id(tx, jid):
        g.ref = str(jid)
        job = tx.execute(JOBS + " WHERE j.id=?", (jid,)).fetchone()
        m.require(job, "岗位不存在", "JOB_NOT_FOUND")
        return job

    def disabled_page():
        # Only reached after password verification or from a valid prior session.
        with db.transaction(write=False) as tx:
            user = appeals.account(tx, g.actor_id)
            if not user or user["enabled"]:
                return redirect("/auth/login")
            last = appeals.latest(tx, user)
        sessions.revoke(session.get("token"))
        g.user = None
        session.clear()
        session["csrf"] = secrets.token_hex(24)
        session["appeal"] = [user["id"], user["event"], g.timestamp + 900]
        return render_template("appeal.html", user=user, last=last, compose=False), 403

    @app.route("/appeal", methods=["GET", "POST"])
    def appeal():
        grant = session.get("appeal")
        if not grant or grant[2] <= g.timestamp or g.user:
            session.pop("appeal", None)
            if request.method == "GET":
                flash("请重新登录后查看申诉进度")
                return redirect("/auth/login")
            raise BusinessError("FORBIDDEN", "申诉页面已失效，请重新登录")
        uid, event, _ = grant
        g.actor_id, g.ref = uid, str(uid)
        with db.transaction(write=request.method == "POST") as tx:
            user = appeals.account(tx, uid)
            if not user or event != user["event"]:
                session.pop("appeal", None)
                raise BusinessError("FORBIDDEN", "账号状态已变化，请重新登录")
            if user["enabled"]:
                session.pop("appeal", None)
                flash("申诉已通过，账号已恢复。请重新登录。")
                return redirect("/auth/login", 303)
            if request.method == "POST":
                appeals.submit(tx, user, request.form, g.now)
                return redirect("/appeal", 303)
            last = appeals.latest(tx, user)
        return render_template("appeal.html", user=user, last=last, compose=True)

    @app.get("/appeals")
    def appeal_queue():
        history = request.args.get("view") == "history"
        page = min(number(request.args.get("page", 1)), 1000000)
        with db.transaction(write=False) as tx:
            actor(tx, "admin")
            rows = tx.execute(
                """SELECT a.*,u.username,u.role,u.display_name,u.organization,d.detail AS disabled_reason,
                          d.created_at AS disabled_at,r.username AS reviewer
                   FROM account_appeals a JOIN users u ON u.id=a.user_id
                   LEFT JOIN audit_logs d ON d.id=a.disable_event
                   LEFT JOIN users r ON r.id=a.reviewer_id
                   WHERE (a.status='pending')=?
                   ORDER BY coalesce(a.reviewed_at,a.submitted_at) DESC,a.id DESC
                   LIMIT 21 OFFSET ?""",
                (not history, (page - 1) * 20),
            ).fetchall()
        return render_template(
            "appeals.html",
            rows=rows[:20],
            more=len(rows) > 20,
            page=page,
            history=history,
        )

    @app.post("/actions/review-appeal")
    def review_appeal():
        with db.transaction() as tx:
            reviewer, _ = actor(tx, "admin")
            appeal_id = number(request.form.get("id"))
            restored = appeals.review(tx, reviewer, appeal_id, request.form, g.now)
            if restored:
                # Drop all old logins before another request can see the enabled row.
                sessions.revoke_all(restored)
        flash("申诉已通过，账号已恢复" if restored else "申诉已驳回，账号仍停用")
        return redirect("/appeals", 303)

    @app.route("/auth/<any(login,register):mode>", methods=["GET", "POST"])
    def auth(mode):
        session.pop("appeal", None)
        if g.user:
            return redirect("/")
        if request.method == "POST":
            data = request.form
            with db.transaction() as tx:
                if mode == "register":
                    m.create_user(
                        tx,
                        data.get("username", ""),
                        data.get("password", ""),
                        data.get("role"),
                        g.now,
                    )
                    flash("注册成功，请登录")
                    return redirect("/auth/login")
                account = tx.execute(
                    "SELECT id FROM users WHERE username=?",
                    (data.get("username", "").strip(),),
                ).fetchone()
                g.ref = str(account["id"]) if account else "unknown"
                try:
                    uid = m.authenticate(tx, data)
                except BusinessError as error:
                    if error.code == "ACCOUNT_DISABLED":
                        g.actor_id = account["id"]
                    raise
                m.audit(tx, uid, "login", "user", uid, "", g.now)
                token = sessions.issue_for_authenticated_user(uid)
            session.clear()
            session["token"] = token
            return redirect("/")
        return render_template("auth.html", mode=mode)

    @app.post("/logout")
    def logout():
        sessions.revoke(session.get("token"))
        session.clear()
        return redirect("/auth/login")

    def query_filters(*keys):
        return {
            k: request.args[k].strip() for k in keys if request.args.get(k, "").strip()
        }

    def job_filters():
        return query_filters(
            "title", "location", "pay_unit", "id", "status", "sort", "available"
        )

    def list_context():
        return {**job_filters(), **query_filters("page")}

    def page_number():
        page = number(request.args.get("page", 1))
        m.require(page <= 1000000, "页码过大")
        return page

    @app.get("/")
    def index():
        page = page_number()
        filters = job_filters()
        with db.transaction(write=False) as tx:
            uid, role = actor(tx)
            if filters.get("id"):
                filters["id"] = number(filters["id"])
            jobs, total = job_listing(tx, uid, role, g.now, filters, page)
        if not jobs and page > 1:
            return redirect(url_for("index", **filters))
        return render_template(
            "jobs.html",
            jobs=jobs,
            total=total,
            more=page * 12 < total,
            page=page,
            filters=filters,
            back={**filters, **({"page": page} if page > 1 else {})},
        )

    @app.get("/jobs/<int:jid>")
    def detail(jid):
        with db.transaction(write=False) as tx:
            uid, role = actor(tx)
            job = job_by_id(tx, number(jid))
            own = tx.execute(
                "SELECT status FROM applications WHERE student_id=? AND job_id=?",
                (uid, jid),
            ).fetchone()
            public = (
                job["enabled"]
                and job["status"] == "approved"
                and job["deadline"] > g.now
            )
            m.require(
                role == "admin"
                or job["employer_id"] == uid
                or (role == "student" and (public or own)),
                "无权查看该岗位",
                "FORBIDDEN",
            )
            reviews = (
                []
                if role == "student"
                else tx.execute(
                    "SELECT r.*,u.username FROM job_reviews r JOIN users u ON r.reviewer_id=u.id WHERE job_id=? ORDER BY r.id DESC",
                    (jid,),
                ).fetchall()
            )
        return render_template(
            "detail.html",
            job=job,
            own=own,
            public=public,
            reviews=reviews,
            context=list_context(),
            back=url_for("index", **list_context()),
        )

    @app.get("/publish")
    def publish():
        with db.transaction(write=False) as tx:
            uid, _ = actor(tx, "employer")
            job = (
                job_by_id(tx, number(request.args["id"]))
                if "id" in request.args
                else None
            )
            if job:
                m.require(
                    job["employer_id"] == uid
                    and job["status"] in ("pending_review", "rejected"),
                    "无法编辑此岗位",
                    "FORBIDDEN",
                )
        return render_template("publish.html", job=job)

    @app.get("/<any(profile,applications,accounts,audit):section>")
    def panel(section):
        with db.transaction(write=False) as tx:
            uid, role = actor(
                tx,
                *{
                    "profile": (),
                    "applications": ("student", "employer"),
                    "accounts": ("admin",),
                    "audit": ("admin",),
                }[section],
            )
            filters = query_filters("q", "status")
            page = page_number()
            rows, more = panel_rows(tx, section, uid, role, filters, page)
        if section != "profile" and not rows and page > 1:
            return redirect(url_for("panel", section=section, **filters))
        return render_template(
            "panel.html",
            section=section,
            rows=rows,
            page=page,
            more=more,
            filters=filters,
            return_job=request.args.get("return_job") if role == "student" else None,
        )

    @app.post(
        "/actions/<any(profile,save,review,close,disable,apply,withdraw,decide):action>"
    )
    def command(action):
        data = request.form
        ref = (
            number(data.get("id"))
            if action != "profile" and (action != "save" or data.get("id"))
            else None
        )
        g.ref = str(ref or g.user["id"])
        target = "/"
        message = {
            "apply": "申请已提交，可在我的申请中查看进度",
            "withdraw": "申请已撤回",
            "decide": "已录用该申请人"
            if data.get("decision") == "accept"
            else "已拒绝该申请",
            "disable": "账号已停用",
            "profile": "个人资料已保存",
            "review": "岗位已通过审核"
            if data.get("decision") == "approve"
            else "岗位已驳回",
            "close": "岗位已关闭",
            "save": "岗位已提交审核",
        }[action]
        if action in ("apply", "withdraw", "decide"):
            token = session["token"]
            g.logged = True
            if action == "apply":
                service.submit_application(token, ref)
            elif action == "withdraw":
                service.withdraw_application(token, ref)
            else:
                service.decide_application(
                    token, ref, data.get("decision"), data.get("reason")
                )
            target = "/applications"
        else:
            with db.transaction() as tx:
                uid, role = actor(
                    tx,
                    *{
                        "profile": (),
                        "save": ("employer",),
                        "review": ("admin",),
                        "close": ("admin", "employer"),
                        "disable": ("admin",),
                    }[action],
                )
                g.now = (
                    clock().astimezone(BUSINESS_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")
                )
                detail_text = ""
                kind = "job"
                if action == "profile":
                    m.profile(tx, uid, data)
                    ref = uid
                    kind = "user"
                    target = "/profile"
                    if role == "student" and data.get("return_job"):
                        target = url_for("detail", jid=number(data["return_job"]))
                elif action == "disable":
                    detail_text = m.field(data, "reason", "停用原因", 500)
                    m.disable(tx, uid, ref, detail_text, g.now)
                    kind = "user"
                    target = "/accounts"
                else:
                    job = job_by_id(tx, ref) if ref else None
                    if action == "save":
                        g.editing = job
                        ref = m.save_job(tx, uid, data, g.now, job)
                    elif action == "review":
                        detail_text = m.review(tx, uid, job, data, g.now)
                    else:
                        m.require(
                            role == "admin" or job["employer_id"] == uid,
                            "只能关闭本人岗位",
                            "FORBIDDEN",
                        )
                        detail_text = m.close(
                            tx, job, m.field(data, "reason", "关闭原因", 500), g.now
                        )
                        if detail_text == "already_closed":
                            message = "该岗位已关闭"
                    context = list_context() if action in ("review", "close") else {}
                    target = url_for("detail", jid=ref, **context)
                m.audit(tx, uid, action, kind, ref, detail_text, g.now)
        if action in ("disable", "decide", "withdraw"):
            target = url_for(
                "panel", section=target[1:], **query_filters("q", "status", "page")
            )
        flash(message)
        return redirect(target, 303)

    return app
