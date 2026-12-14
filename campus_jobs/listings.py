"""Read models for paginated pages. All queries run in the caller's read transaction."""

from .management import require

JOB_FIELDS = """j.*,coalesce(u.organization,u.username) owner,u.enabled,
 (SELECT count(*) FROM applications a WHERE a.job_id=j.id AND a.status='accepted') hired"""
JOB_FROM = " FROM jobs j JOIN users u ON j.employer_id=u.id"
JOBS = (
    "SELECT " + JOB_FIELDS + ",u.display_name owner_name,u.contact owner_contact,"
    "u.phone owner_phone,u.email owner_email" + JOB_FROM
)

SORTS = {
    "new": "j.submitted_at DESC, j.id DESC",
    "deadline": "j.deadline, j.id",
}


def job_listing(tx, uid, role, now, filters, page):
    conditions, args = [], []
    fields = JOB_FIELDS
    source = JOB_FROM
    if role == "student":
        fields += ", own.status AS applied"
        source += " LEFT JOIN applications own ON own.job_id=j.id AND own.student_id=?"
        conditions.extend(["j.status='approved'", "j.deadline>?", "u.enabled=1"])
        args.extend([uid, now])
        if filters.get("available"):
            conditions.extend(
                [
                    "(own.id IS NULL OR own.status='withdrawn')",
                    "(SELECT count(*) FROM applications x WHERE x.job_id=j.id AND x.status='accepted') < j.headcount",
                ]
            )
    elif role == "employer":
        conditions.append("j.employer_id=?")
        args.append(uid)
    if role != "student" and filters.get("status"):
        conditions.append("j.status=?")
        args.append(filters["status"])
    for key, expr in (
        ("title", "instr(j.title,?)>0"),
        ("location", "instr(j.location,?)>0"),
        ("pay_unit", "j.pay_unit=?"),
        ("id", "j.id=?"),
    ):
        if value := filters.get(key):
            conditions.append(expr)
            args.append(value)
    if conditions:
        source += " WHERE " + " AND ".join(conditions)
    order = SORTS.get(filters.get("sort"), SORTS["new"])
    total = tx.execute("SELECT count(*)" + source, args).fetchone()[0]
    jobs = tx.execute(
        "SELECT " + fields + source + " ORDER BY " + order + " LIMIT 12 OFFSET ?",
        (*args, (page - 1) * 12),
    ).fetchall()
    return jobs, total


def panel_rows(tx, section, uid, role, filters, page):
    """Fetch one extra row so the last full page never links to an empty page."""
    args = []
    if section == "applications":
        scope = "a.student_id=?" if role == "student" else "j.employer_id=?"
        args.append(uid)
        if filters.get("status"):
            scope += " AND a.status=?"
            args.append(filters["status"])
        if filters.get("q"):
            scope += " AND instr(j.title,?)>0"
            args.append(filters["q"])
        sql = (
            """SELECT a.*,j.title,j.status job_status,j.deadline,j.headcount,
                  u.display_name,u.contact,u.phone,u.email,j.location,
                  (SELECT count(*) FROM applications x WHERE x.job_id=j.id AND x.status='accepted') hired
                 FROM applications a JOIN jobs j ON a.job_id=j.id JOIN users u ON a.student_id=u.id
                 WHERE """
            + scope
            + " ORDER BY a.updated_at DESC,a.id DESC"
        )
    elif section == "accounts":
        sql = "SELECT id,username,display_name,organization,role,enabled FROM users WHERE 1"
        if filters.get("q"):
            sql += " AND (instr(username,?)>0 OR instr(display_name,?)>0 OR (role!='student' AND instr(organization,?)>0))"
            args.extend([filters["q"]] * 3)
        if filters.get("status"):
            require(filters["status"] in ("enabled", "disabled"), "账号状态无效")
            sql += " AND enabled=?"
            args.append(filters["status"] == "enabled")
        sql += " ORDER BY id DESC"
    elif section == "audit":
        sql = """SELECT l.*, u.username FROM audit_logs l
                 LEFT JOIN users u ON u.id=l.actor_id WHERE 1"""
        if filters.get("q"):
            sql += " AND (instr(u.username,?)>0 OR instr(l.action,?)>0)"
            args.extend([filters["q"], filters["q"]])
        if filters.get("status"):
            sql += " AND l.result=?"
            args.append(filters["status"])
        sql += " ORDER BY l.id DESC"
    else:
        return [], False
    size = 100 if section == "audit" else 20
    rows = tx.execute(
        sql + " LIMIT ? OFFSET ?", (*args, size + 1, (page - 1) * size)
    ).fetchall()
    return rows[:size], len(rows) > size
