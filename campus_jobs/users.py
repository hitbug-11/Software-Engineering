"""Minimal user-module interfaces used by the application module."""

import secrets
import sqlite3
from threading import Lock

from .models import Actor, BusinessError, Role
from .repository import Repository


class SessionStore:
    """Keep opaque sessions inside the process, not client-supplied user IDs.

    This lab supplies the post-authentication boundary, not a login endpoint.
    Only trusted setup/login code may issue sessions. Demo users are fixtures.
    """

    def __init__(self) -> None:
        """Create an empty, thread-safe session map."""
        self._sessions: dict[str, int] = {}
        self._lock = Lock()

    def issue_for_authenticated_user(self, user_id: int) -> str:
        """Issue a token after a trusted adapter has authenticated the user."""
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[token] = user_id
        return token

    def user_id(self, token: str) -> int | None:
        """Resolve an opaque token without accepting a user ID as identity."""
        if not isinstance(token, str):
            return None
        with self._lock:
            return self._sessions.get(token)

    def revoke_all(self, user_id: int) -> None:
        """An account reinstatement must not reactivate old browser sessions."""
        with self._lock:
            for token, uid in list(self._sessions.items()):
                if uid == user_id:
                    del self._sessions[token]

    def revoke(self, token: str) -> bool:
        """Revoke one session; retries and unknown tokens safely return False.

        This affects subsequent identity resolution, not an operation that
        already resolved its actor. Other sessions for the user stay valid.
        """
        if not isinstance(token, str):
            return False
        with self._lock:
            return self._sessions.pop(token, None) is not None


class UserService:
    """Re-read account status on every protected operation."""

    def __init__(self, sessions: SessionStore, repository: Repository) -> None:
        """Receive the trusted session map and data-access dependency."""
        self.sessions = sessions
        self.repository = repository

    def resolve_actor(self, token: str, tx: sqlite3.Connection) -> Actor:
        """Reject unknown sessions, deleted users and disabled accounts."""
        user_id = self.sessions.user_id(token)
        user = self.repository.read_user(tx, user_id) if user_id else None
        if user is None:
            raise BusinessError("NOT_AUTHENTICATED", "请先登录")
        if not user["enabled"]:
            raise BusinessError("ACCOUNT_DISABLED", "账号已停用")
        return Actor(user["id"], Role(user["role"]))

    def require_student_profile(
        self, actor: Actor, tx: sqlite3.Connection
    ) -> None:
        """Require a student's current name and contact before submission."""
        if actor.role is not Role.STUDENT:
            raise BusinessError("FORBIDDEN", "仅学生可以提交申请")
        user = self.repository.read_user(tx, actor.id)
        name = (user["display_name"] or "").strip()
        contact = (user["contact"] or "").strip()
        if not (1 <= len(name) <= 50 and 5 <= len(contact) <= 50):
            raise BusinessError("PROFILE_INCOMPLETE", "请补全姓名和联系方式")
