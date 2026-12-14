"""Account and vacancy commands. The caller owns the write transaction."""

import hashlib
import re
from datetime import datetime
from decimal import Decimal

from werkzeug.security import check_password_hash, generate_password_hash

from .models import BusinessError
from .profiles import EMAIL, PHONE, PROFILE_FIELDS
from .repository import AuditRepository


def require(condition, message, code="INVALID_INPUT"):
    if not condition:
        raise BusinessError(code, message)


def field(data, key, label, maximum, minimum=1):
    value = data.get(key, "").strip()
    require(
        minimum <= len(value) <= maximum and "\x00" not in value,
        f"{label}须为 {minimum} 至 {maximum} 个字符",
    )
    return value


def audit(tx, uid, action, kind, ref, detail, now, result="success"):
    AuditRepository().record(tx, uid, action, kind, str(ref), result, detail, now)


def create_user(tx, username, password, role, now, *, admin=False):
    username = username.strip()
    require(
        re.fullmatch(r"[A-Za-z0-9_]{3,32}", username),
        "用户名须为 3 至 32 位字母、数字或下划线",
    )
    require(8 <= len(password) <= 64, "密码须为 8 至 64 个字符")
    require(
        role in (("admin",) if admin else ("student", "employer")),
        "不可注册该角色",
        "FORBIDDEN",
    )
    require(
        not tx.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone(),
        "用户名已存在",
    )
    uid = tx.execute(
        "INSERT INTO users(username,password_hash,role,created_at) VALUES(?,?,?,?)",
        (username, generate_password_hash(password), role, now),
    ).lastrowid
    audit(tx, uid, "register", "user", uid, role, now)
    return uid


def authenticate(tx, data):
    row = tx.execute(
        "SELECT * FROM users WHERE username=?", (data.get("username", "").strip(),)
    ).fetchone()
    password = data.get("password", "")
    require(
        row
        and len(password) <= 64
        and check_password_hash(row["password_hash"], password),
        "用户名或密码错误",
        "LOGIN_FAILED",
    )
    require(row["enabled"], "账号已停用", "ACCOUNT_DISABLED")
    return row["id"]


def profile(tx, uid, data):
    """Only editable fields for the stored role can be saved."""
    role = tx.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()["role"]
    name = field(data, "display_name", "姓名", 50)
    extra = ("major", "grade") if role == "student" else ("position",)
    values = dict.fromkeys(PROFILE_FIELDS)
    for key in ("organization", "department", "phone", "email", *extra):
        label, limit = PROFILE_FIELDS[key]
        values[key] = field(data, key, label, limit, 0) or None

    phone, email = values["phone"], values["email"]
    require(phone or email, "手机号和电子邮箱请至少填写一项")
    require(not phone or PHONE.fullmatch(phone), "请输入有效的 11 位中国大陆手机号")
    require(not email or EMAIL.fullmatch(email), "请填写有效的电子邮箱，例如 name@example.com")
    # Keep a compatible primary contact for the original application service.
    tx.execute(
        """UPDATE users SET display_name=:name,contact=:contact,
           organization=:organization,department=:department,major=:major,
           grade=:grade,position=:position,phone=:phone,email=:email WHERE id=:uid""",
        dict(values, name=name, contact=phone or email, uid=uid),
    )


def vacancy_fields(data, now):
    fields = [
        field(data, k, label, n)
        for k, label, n in (
            ("title", "岗位名称", 50),
            ("content", "工作内容", 1000),
            ("location", "地点", 100),
        )
    ]
    times = []
    for key in ("deadline", "starts_at", "ends_at"):
        value = data.get(key, "").strip().replace("T", " ")
        try:
            dt = datetime.strptime(value, "%Y-%m-%d %H:%M")
        except ValueError:
            raise BusinessError(
                "INVALID_INPUT", "请填写有效的日期和时间，精确到分钟"
            ) from None
        require(dt.strftime("%Y-%m-%d %H:%M") == value, "日期格式应为 YYYY-MM-DD HH:mm")
        times.append(value + ":00")
    require(
        now < times[0] < times[1] < times[2],
        "须满足当前时间 < 截止时间 < 开工时间 < 结束时间",
    )
    wage = data.get("wage", "").strip()
    require(
        re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,2})?", wage),
        "报酬须为 0 至 99999.99 元，最多两位小数",
    )
    count = data.get("headcount", "").strip()
    require(re.fullmatch(r"[1-9][0-9]{0,2}", count), "招聘人数须为 1 至 999 的整数")
    unit = data.get("pay_unit")
    require(unit in ("hour", "day"), "请选择计薪方式")
    return (*fields, *times, int(Decimal(wage) * 100), int(count), unit, now)


def revision(job):
    keys = "id title content location starts_at ends_at deadline wage_cents headcount pay_unit status submitted_at".split()
    return hashlib.sha256(repr(tuple(job[k] for k in keys)).encode()).hexdigest()


def save_job(tx, uid, data, now, job=None):
    if job:
        require(job["employer_id"] == uid, "只能编辑本人岗位", "FORBIDDEN")
        require(
            job["status"] in ("pending_review", "rejected")
            and data.get("revision") == revision(job),
            "岗位已变化，请刷新后重试",
            "STALE_JOB",
        )
    values = vacancy_fields(data, now)
    if job:
        tx.execute(
            """UPDATE jobs SET title=?,content=?,location=?,deadline=?,starts_at=?,ends_at=?,wage_cents=?,headcount=?,pay_unit=?,submitted_at=?,status='pending_review' WHERE id=?""",
            (*values, job["id"]),
        )
        return job["id"]
    return tx.execute(
        """INSERT INTO jobs(title,content,location,deadline,starts_at,ends_at,wage_cents,headcount,pay_unit,submitted_at,status,employer_id)
        VALUES(?,?,?,?,?,?,?,?,?,?,'pending_review',?)""",
        (*values, uid),
    ).lastrowid


def review(tx, uid, job, data, now):
    require(
        job["status"] == "pending_review" and data.get("revision") == revision(job),
        "岗位已更新或已审核，请刷新核对",
    )
    require(
        tx.execute(
            "SELECT enabled FROM users WHERE id=?", (job["employer_id"],)
        ).fetchone()[0],
        "发布账号已停用",
    )
    decision = data.get("decision")
    require(decision in ("approve", "reject"), "请选择审核结果")
    if decision == "approve":
        require(job["deadline"] > now, "申请已截止，请驳回并通知招聘方修改时间")
    reason = field(data, "reason", "驳回原因", 500, 1 if decision == "reject" else 0)
    tx.execute(
        "INSERT INTO job_reviews(job_id,reviewer_id,decision,reason,reviewed_at) VALUES(?,?,?,?,?)",
        (job["id"], uid, decision, reason, now),
    )
    tx.execute(
        "UPDATE jobs SET status=? WHERE id=?",
        ("approved" if decision == "approve" else "rejected", job["id"]),
    )
    return decision


def close(tx, job, reason, now):
    if job["status"] == "closed":
        return "already_closed"
    require(job["status"] == "approved", "仅可关闭审核通过的岗位")
    tx.execute(
        "UPDATE jobs SET status='closed',closed_at=?,close_reason=? WHERE id=?",
        (now, reason, job["id"]),
    )
    return "closed"


def disable(tx, uid, target, reason, now):
    require(target != uid, "不能停用自己的管理员账号")
    require(
        tx.execute(
            "UPDATE users SET enabled=0 WHERE id=? AND enabled=1", (target,)
        ).rowcount,
        "账号不存在或已停用",
    )
    for job in tx.execute(
        "SELECT * FROM jobs WHERE employer_id=? AND status='approved'", (target,)
    ).fetchall():
        close(tx, job, reason, now)
        audit(tx, uid, "close", "job", job["id"], "owner_disabled", now)
