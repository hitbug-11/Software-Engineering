"""Run the application-module demonstration with python -m campus_jobs."""

from pathlib import Path
from tempfile import TemporaryDirectory

from . import FEATURES
from .applications import current_time
from .bootstrap import build_service, seed_demo_data
from .database import Database
from .models import BusinessError
from .users import SessionStore


def main() -> None:
    """Exercise real SQLite storage without altering any existing database."""
    print("features: " + ", ".join(FEATURES))
    with TemporaryDirectory(prefix="campus-jobs-") as directory:
        database = Database(Path(directory) / "demo.sqlite3")
        database.initialize()
        seed_demo_data(database, current_time())
        sessions = SessionStore()
        tokens = {
            uid: sessions.issue_for_authenticated_user(uid)
            for uid in (1, 2, 3, 4)
        }
        service = build_service(database, sessions)

        def expected_error(label, action):
            try:
                action()
            except BusinessError as error:
                print(f"{label}: {error.code}")
            else:
                raise AssertionError(f"Expected rejection: {label}")

        first = service.submit_application(tokens[1], 1)
        print(f"submit: id={first.id}, status={first.status.value}")
        expected_error("duplicate", lambda: service.submit_application(
            tokens[1], 1
        ))
        first = service.withdraw_application(tokens[1], first.id)
        print(f"withdraw: {first.status.value}")
        first = service.withdraw_application(tokens[1], first.id)
        print(f"repeat withdraw: {first.status.value}")
        restored = service.submit_application(tokens[1], 1)
        print(f"reapply: id={restored.id}, same_id={restored.id == first.id}")
        second = service.submit_application(tokens[2], 1)
        print(f"second pending: id={second.id}, no quota reserved")
        expected_error("other employer", lambda: service.decide_application(
            tokens[4], first.id, "accept"
        ))
        first = service.decide_application(tokens[3], first.id, "accept")
        print(f"accept first: {first.status.value}")
        expected_error("accept second", lambda: service.decide_application(
            tokens[3], second.id, "accept"
        ))
        second = service.decide_application(
            tokens[3], second.id, "reject", "录用名额已满"
        )
        print(f"reject second: {second.status.value}")
        own = service.query_applications(tokens[1])
        print(f"student one query: {len(own)} record, {own[0].status.value}")
        with database.transaction(write=False) as tx:
            available = service.jobs.list_available_jobs(tx, current_time())
        print("available jobs after acceptance: "
              f"{[job.id for job in available]}")
        print(f"revoke student session: {sessions.revoke(tokens[1])}")
        expected_error("revoked session", lambda: service.query_applications(
            tokens[1]
        ))
        with database.transaction(write=False) as tx:
            for row in tx.execute(
                "SELECT result, COUNT(*) AS n FROM audit_logs "
                "GROUP BY result ORDER BY result"
            ):
                print(f"audit {row['result']}: {row['n']}")
            print(f"foreign key violations: "
                  f"{len(tx.execute('PRAGMA foreign_key_check').fetchall())}")
        print("Demo completed; temporary database removed on exit.")


if __name__ == "__main__":
    main()
