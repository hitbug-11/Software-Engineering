"""Reproduce LAB9-01 against real SQLite without changing existing data."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from campus_jobs.bootstrap import build_service, seed_demo_data
from campus_jobs.database import Database
from campus_jobs.models import BusinessError
from campus_jobs.users import SessionStore


def main():
    seeded_at = datetime(2026, 12, 8, 1, tzinfo=timezone.utc)
    checked_at = seeded_at + timedelta(hours=20)
    with TemporaryDirectory() as directory:
        database = Database(Path(directory) / "reproduce.db")
        database.initialize()
        seed_demo_data(database, seeded_at)
        sessions = SessionStore()
        token = sessions.issue_for_authenticated_user(1)
        service = build_service(database, sessions, lambda: checked_at)
        with database.transaction(write=False) as tx:
            deadline = tx.execute(
                "SELECT deadline FROM jobs WHERE id=1"
            ).fetchone()[0]
            available = [job.id for job in service.jobs.list_available_jobs(
                tx, checked_at
            )]
        try:
            result = service.submit_application(token, 1).status.value
        except BusinessError as error:
            result = error.code
        expected = {
            "deadline": "2026-12-09 09:00:00",
            "available_jobs": [1, 2], "submit_result": "pending",
        }
        actual = {
            "deadline": deadline, "available_jobs": available,
            "submit_result": result,
        }
        print(json.dumps({
            "seeded_at": seeded_at.isoformat(),
            "checked_at": checked_at.isoformat(),
            "expected": expected, "actual": actual,
            "matches_expected": actual == expected,
        }, indent=2, ensure_ascii=False))
        return 0 if actual == expected else 1


if __name__ == "__main__":
    raise SystemExit(main())
