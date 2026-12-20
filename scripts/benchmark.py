"""NFR-01. Time complete HTTP responses with ten independent cookie jars."""

import http.cookiejar
import re
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from werkzeug.serving import make_server

from campus_jobs.cli import demo
from campus_jobs.database import Database
from campus_jobs.web import create_app


def main():
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "load.db")
        db.initialize()
        demo(db, "benchmark-only")
        with db.transaction() as tx:
            tx.execute("""WITH RECURSIVE n(v) AS (SELECT 7 UNION ALL SELECT v+1 FROM n WHERE v<1000)
        INSERT INTO jobs SELECT v,employer_id,title||v,content,location,starts_at,ends_at,wage_cents,pay_unit,headcount,deadline,status,submitted_at,closed_at,close_reason FROM jobs,n WHERE id=1""")
            tx.executemany(
                """INSERT INTO users(id,username,password_hash,role,enabled,display_name,contact,created_at,email)
                SELECT ?,?,password_hash,role,enabled,display_name,contact,created_at,email FROM users WHERE id=3""",
                [(i, f"user{i}") for i in range(4, 17)],
            )
            tx.execute("""INSERT INTO applications(student_id,job_id,status,submitted_at,updated_at)
            SELECT u.id,j.id,'pending',j.submitted_at,j.submitted_at FROM users u CROSS JOIN jobs j WHERE u.id BETWEEN 4 AND 6""")
            assert tuple(
                tx.execute(
                    "SELECT (SELECT count(*) FROM jobs),(SELECT count(*) FROM applications)"
                ).fetchone()
            ) == (1000, 3000)
        server = make_server("127.0.0.1", 0, create_app(db.path), threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"

        def send(client, path, data=None):
            body = urllib.parse.urlencode(data).encode() if data else None
            with client.open(base + path, body, timeout=15) as r:
                return r.read().decode()

        def token(html):
            return re.search('name="csrf" value="([^"]+)"', html)[1]

        clients = []
        for uid in range(7, 17):
            client = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
            )
            csrf = token(send(client, "/auth/login"))
            home = send(
                client,
                "/auth/login",
                dict(username=f"user{uid}", password="benchmark-only", csrf=csrf),
            )
            clients.append((client, token(home)))
        barrier = threading.Barrier(10)

        def run(i):
            client, csrf = clients[i]
            result = []
            for job in (1, 2):
                for action in ("query", "submit"):
                    barrier.wait(timeout=20)
                    start = time.perf_counter()
                    if action == "query":
                        html = send(client, f"/?id={job}")
                    else:
                        html = send(client, "/actions/apply", dict(id=job, csrf=csrf))
                    seconds = time.perf_counter() - start
                    assert ("查看详情" if action == "query" else "待处理") in html
                    result.append((action, seconds))
            return result

        try:
            with ThreadPoolExecutor(max_workers=10) as pool:
                results = list(pool.map(run, range(10)))
            with db.transaction(write=False) as tx:
                assert (
                    tx.execute("SELECT count(*) FROM applications").fetchone()[0]
                    == 3020
                )
            print(
                "1000 jobs, 3000 initial applications, 10 clients, HTTP including redirects"
            )
            for action, limit in (("query", 2), ("submit", 3)):
                values = sorted(t for batch in results for k, t in batch if k == action)
                count = sum(t <= limit for t in values)
                print(action, ",".join(f"{t:.6f}" for t in values))
                print(
                    f"{count}/20 within {limit}s, p95={values[18]:.4f}s, max={max(values):.4f}s"
                )
                assert count >= 19
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
