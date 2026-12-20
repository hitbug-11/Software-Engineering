"""Local server, isolated demo, and verified SQLite snapshots."""

import argparse
import getpass
import secrets
import sqlite3
from datetime import timedelta
from pathlib import Path

from .applications import current_time
from .database import Database
from .management import create_user, profile, review, revision, save_job
from .models import BusinessError
from .web import create_app


def snapshot(source, target):
    """Copy a consistent database into a new file and verify it."""
    if not source.is_file():
        raise ValueError("找不到源数据库")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with target.open("xb"):
        pass
    target.chmod(0o600)
    try:
        src = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
            if (
                dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or dst.execute("PRAGMA foreign_key_check").fetchall()
            ):
                raise ValueError("数据库完整性检查失败")
            tables = ["users", "jobs", "applications", "job_reviews", "audit_logs"]
            if dst.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='account_appeals'"
            ).fetchone():
                tables.append("account_appeals")
            return {
                t: dst.execute("SELECT count(*) FROM " + t).fetchone()[0]
                for t in tables
            }
        finally:
            src.close()
            dst.close()
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def demo(db, password):
    now = current_time()
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    with db.transaction() as tx:
        for role, name, organization, details in (
            ("admin", "陈老师", "校园服务中心", dict(department="学生事务部", position="管理员")),
            (
                "employer",
                "周老师",
                "图书馆读者服务部",
                dict(department="读者服务组", position="负责人"),
            ),
            (
                "student",
                "林同学",
                "示例大学",
                dict(department="计算机学院", major="软件工程", grade="大三"),
            ),
        ):
            uid = create_user(tx, role, password, role, stamp, admin=role == "admin")
            profile(
                tx,
                uid,
                dict(
                    display_name=name,
                    organization=organization,
                    email=role + "@example.invalid",
                    **details,
                ),
            )
        for i, (title, location, wage, unit, content) in enumerate(
            [
                (
                    "图书整理助理",
                    "校图书馆 · 二楼",
                    22,
                    "hour",
                    "协助图书归架、书架整理和读者指引。每班两小时，可按课表安排。",
                ),
                (
                    "校园开放日志愿讲解",
                    "行政楼 · 访客中心",
                    160,
                    "day",
                    "带领访客参观校园，介绍学习空间和校园服务。岗前提供路线培训。",
                ),
                (
                    "展览现场协助",
                    "艺术中心 · 展厅",
                    26,
                    "hour",
                    "协助观众签到、展品导览和现场秩序维护。",
                ),
                (
                    "自习室值班助理",
                    "教学楼 · A 区",
                    20,
                    "hour",
                    "协助预约核验、座位引导和闭馆检查。",
                ),
                (
                    "校史资料录入",
                    "档案馆 · 阅览室",
                    24,
                    "hour",
                    "核对电子目录并整理公开校史资料。",
                ),
                (
                    "读书会活动助理",
                    "校图书馆 · 报告厅",
                    120,
                    "day",
                    "协助活动布置和签到，整理反馈。",
                ),
            ]
        ):
            times = {
                k: (now + timedelta(days=i + n)).strftime("%Y-%m-%dT%H:%M")
                for k, n in (("deadline", 7), ("starts_at", 8), ("ends_at", 9))
            }
            jid = save_job(
                tx,
                2,
                dict(
                    title=title,
                    location=location,
                    wage=str(wage),
                    pay_unit=unit,
                    content=content,
                    headcount=str(i % 3 + 1),
                    **times,
                ),
                stamp,
            )
            if i != 5:
                job = tx.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
                review(
                    tx, 1, job, dict(revision=revision(job), decision="approve"), stamp
                )


def main():
    parser = argparse.ArgumentParser(description="校园兼职信息管理平台")
    parser.add_argument("--db", type=Path, default=Path("instance/campus.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init").add_argument("--admin", default="admin")
    for name in ("serve", "demo"):
        commands.add_parser(name).add_argument("--port", type=int, default=5050)
    for name in ("backup", "restore"):
        commands.add_parser(name).add_argument("file", type=Path)
    args = parser.parse_args()
    path = args.db.resolve()
    try:
        if args.command == "backup":
            print(snapshot(path, args.file.resolve()))
            return
        if args.command == "restore":
            print(snapshot(args.file.resolve(), path))
            return
        if args.command == "demo":
            from tempfile import TemporaryDirectory

            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "demo.sqlite3"
                db = Database(path)
                db.initialize()
                password = secrets.token_urlsafe(8)
                demo(db, password)
                print(
                    "临时账号 student / employer / admin，共用随机密码",
                    password,
                    flush=True,
                )
                create_app(path, demo_mode=True, port=args.port).run(port=args.port)
            return
        if args.command == "init":
            password = getpass.getpass("管理员密码（8 至 64 位） ")
            if password != getpass.getpass("再次输入 "):
                raise ValueError("两次密码不一致")
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            db = Database(path)
            db.initialize()
            path.chmod(0o600)
            try:
                with db.transaction() as tx:
                    create_user(
                        tx,
                        args.admin,
                        password,
                        "admin",
                        current_time().strftime("%Y-%m-%d %H:%M:%S"),
                        admin=True,
                    )
            except Exception:
                path.unlink()
                raise
            print("已初始化", path)
            return
        if not path.is_file():
            raise ValueError("请先运行 init 初始化数据库")
        create_app(path, port=args.port).run(port=args.port)
    except (OSError, sqlite3.Error, ValueError, BusinessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
