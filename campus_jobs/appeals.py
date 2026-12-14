"""Account appeals. Read the current suspension and make changes in one transaction."""

from .management import audit, field, require


def account(tx, uid):
    # Match the last successful suspension even for accounts disabled before 1.1.
    return tx.execute(
        """SELECT u.id,u.username,u.enabled,d.id AS event,d.detail AS reason,d.created_at
           FROM users u LEFT JOIN audit_logs d ON d.id=(
               SELECT id FROM audit_logs
               WHERE object_type='user' AND object_ref=CAST(u.id AS TEXT)
                 AND action='disable' AND result='success' ORDER BY id DESC LIMIT 1
           ) WHERE u.id=?""",
        (uid,),
    ).fetchone()


def latest(tx, user):
    return tx.execute(
        """SELECT * FROM account_appeals WHERE user_id=? AND disable_event IS ?
           ORDER BY id DESC LIMIT 1""",
        (user["id"], user["event"]),
    ).fetchone()


def submit(tx, user, data, now):
    require(not user["enabled"], "账号已恢复，请重新登录")
    previous = latest(tx, user)
    require(not previous or previous["status"] != "pending", "申诉已提交，请等待审核")
    reason = field(data, "reason", "申诉理由", 500)
    appeal_id = tx.execute(
        """INSERT INTO account_appeals(user_id,disable_event,reason,submitted_at)
           VALUES(?,?,?,?)""",
        (user["id"], user["event"], reason, now),
    ).lastrowid
    audit(tx, user["id"], "submit_appeal", "user", user["id"], f"#{appeal_id}", now)


def review(tx, reviewer, appeal_id, data, now):
    appeal = tx.execute("SELECT * FROM account_appeals WHERE id=?", (appeal_id,)).fetchone()
    require(appeal and appeal["status"] == "pending", "申诉不存在或已处理，请刷新列表")
    uid = appeal["user_id"]
    require(uid != reviewer, "不能审核自己的申诉", "FORBIDDEN")
    user = account(tx, uid)
    require(
        not user["enabled"] and user["event"] == appeal["disable_event"],
        "账号状态已变化，请刷新列表",
    )
    decision = data.get("decision")
    require(decision in ("approve", "reject"), "请选择审核结果")
    approved = decision == "approve"
    reply = field(data, "reply", "审核意见", 500, 0 if approved else 1)
    tx.execute(
        """UPDATE account_appeals SET status=?,reviewer_id=?,reviewed_at=?,reply=?
           WHERE id=?""",
        ("approved" if approved else "rejected", reviewer, now, reply, appeal_id),
    )
    if approved:
        tx.execute("UPDATE users SET enabled=1 WHERE id=?", (uid,))
    audit(tx, reviewer, decision + "_appeal", "user", uid, f"#{appeal_id}", now)
    return uid if approved else None
