"""Exercise installation entry points without leaving a server running."""

import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from campus_jobs.cli import main
from campus_jobs.web import create_app


class CommandTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "persistent.sqlite3"

    def command(self, *args):
        out = StringIO()
        with (
            patch.object(
                sys, "argv", ["campus-jobs", "--db", str(self.db), *map(str, args)]
            ),
            redirect_stdout(out),
            redirect_stderr(out),
        ):
            main()
        return out.getvalue()

    def test_init_backup_restore_and_login(self):
        with patch("getpass.getpass", return_value="local-password"):
            self.command("init", "--admin", "owner")
            with self.assertRaises(SystemExit):
                self.command("init")
        backup = self.root / "snapshots" / "v1.db"
        self.command("backup", backup)
        self.db = self.root / "restored.db"
        self.command("restore", backup)
        with patch("flask.Flask.run") as run:
            self.command("serve", "--port", 5077)
            run.assert_called_once_with(port=5077)
        client = create_app(self.db).test_client()
        client.get("/auth/login")
        with client.session_transaction() as s:
            csrf = s["csrf"]
        response = client.post(
            "/auth/login",
            data=dict(username="owner", password="local-password", csrf=csrf),
            follow_redirects=True,
        )
        self.assertIn("岗位审核", response.text)

    def test_bad_password_and_missing_database(self):
        for passwords in (["short", "short"], ["first-password", "second-password"]):
            with (
                patch("getpass.getpass", side_effect=passwords),
                self.assertRaises(SystemExit),
            ):
                self.command("init")
            self.assertFalse(self.db.exists())
        with self.assertRaises(SystemExit):
            self.command("serve")
        with self.assertRaises(SystemExit):
            self.command("restore", self.root / "missing")
        self.assertFalse(self.db.exists())

    def test_demo_is_disposable(self):
        with patch("flask.Flask.run") as run:
            result = self.command("demo")
            run.assert_called_once()
        self.assertIn("student / employer / admin", result)
        self.assertFalse(self.db.exists())
