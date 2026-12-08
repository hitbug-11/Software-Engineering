"""Application business rules, authorization and outer transactions."""

import logging
import sqlite3
from datetime import datetime
from typing import Callable, TypeVar
from zoneinfo import ZoneInfo

from .database import Database
from .jobs import JobService
from .models import Actor, Application, ApplicationStatus, BusinessError, Role
from .repository import AuditRepository, Repository
from .users import UserService


BUSINESS_TIMEZONE = ZoneInfo("Asia/Shanghai")
SQLITE_INTEGER_MAX = 2 ** 63 - 1
LOGGER = logging.getLogger(__name__)
Result = TypeVar("Result")


def current_time() -> datetime:
    """Return an aware clock value for business timestamps."""
    return datetime.now(BUSINESS_TIMEZONE)


class ApplicationService:
    """Coordinate user/job interfaces and persist atomic state transitions."""

    def __init__(
        self, database: Database, users: UserService, jobs: JobService,
        repository: Repository, audit: AuditRepository,
        clock: Callable[[], datetime] = current_time,
    ) -> None:
        """Inject collaborators and the clock for reproducible tests."""
        self.database = database
        self.users = users
        self.jobs = jobs
        self.repository = repository
        self.audit = audit
        self.clock = clock

    def _now(self) -> str:
        value = self.clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("The business clock must be timezone-aware")
        return value.astimezone(BUSINESS_TIMEZONE).strftime(
            "%Y-%m-%d %H:%M:%S"
        )

    @staticmethod
    def _require_id(record_id: int) -> None:
        if (
            type(record_id) is not int
            or not 1 <= record_id <= SQLITE_INTEGER_MAX
        ):
            raise BusinessError("INVALID_INPUT", "记录ID超出有效整数范围")

    @staticmethod
    def _require_one(updated: int) -> None:
        if updated != 1:
            raise BusinessError("STATE_CONFLICT", "申请状态已改变，请刷新")

    def _record_failure(
        self, token: str, action: str, object_type: str,
        object_ref: str, error: BusinessError,
    ) -> None:
        # The failed business transaction has already rolled back and closed.
        try:
            with self.database.transaction() as tx:
                user_id = self.users.sessions.user_id(token)
                if user_id and self.repository.read_user(tx, user_id) is None:
                    user_id = None
                self.audit.record(
                    tx, user_id, action, object_type, object_ref,
                    "failure", error.code, self._now(),
                )
        except sqlite3.Error:
            # A broken database must not turn a rejected action into success.
            LOGGER.warning("Failed to persist an audit event", exc_info=True)

    def _execute(
        self, token: str, action: str, object_type: str, object_ref: str,
        operation: Callable[[sqlite3.Connection, Actor, str], Result],
        *, write: bool = True,
    ) -> Result:
        try:
            with self.database.transaction(write=write) as tx:
                actor = self.users.resolve_actor(token, tx)
                result = operation(tx, actor, self._now())
            return result  # The context manager has successfully committed.
        except BusinessError as error:
            self._record_failure(token, action, object_type, object_ref, error)
            raise
        except sqlite3.Error as cause:
            error = BusinessError("STORAGE_ERROR", "存储失败，请稍后重试")
            self._record_failure(token, action, object_type, object_ref, error)
            raise error from cause

    def _success(
        self, tx: sqlite3.Connection, actor: Actor, action: str,
        application: Application, now: str, detail: str = "",
    ) -> Application:
        self.audit.record(
            tx, actor.id, action, "application", str(application.id),
            "success", detail or application.status.value, now,
        )
        return application

    def submit_application(self, token: str, job_id: int) -> Application:
        """Create or restore a pending application without reserving quota."""
        def submit(tx, actor, now):
            self._require_id(job_id)
            self.users.require_student_profile(actor, tx)
            job = self.jobs.read_job_context(job_id, tx)
            if job.status != "approved" or now >= job.deadline:
                raise BusinessError("JOB_UNAVAILABLE", "岗位当前不可申请")
            old = self.repository.find_application(tx, actor.id, job_id)
            if old and old.status is not ApplicationStatus.WITHDRAWN:
                code = (
                    "REAPPLICATION_FORBIDDEN"
                    if old.status is ApplicationStatus.REJECTED
                    else "DUPLICATE_APPLICATION"
                )
                raise BusinessError(code, "该岗位已有不可重复提交的申请")
            if self.repository.count_accepted(tx, job_id) >= job.headcount:
                raise BusinessError("QUOTA_FULL", "岗位录用名额已满")
            if old:
                self._require_one(self.repository.restore_application(
                    tx, old.id, now
                ))
                application_id = old.id
            else:
                application_id = self.repository.create_application(
                    tx, actor.id, job_id, now
                )
            application = self.repository.read_application(tx, application_id)
            return self._success(
                tx, actor, "submit_application", application, now,
                "restored" if old else "created",
            )

        return self._execute(
            token, "submit_application", "job", str(job_id), submit
        )

    def _read_application(
        self, tx: sqlite3.Connection, application_id: int
    ) -> Application:
        self._require_id(application_id)
        application = self.repository.read_application(tx, application_id)
        if application is None:
            raise BusinessError("APPLICATION_NOT_FOUND", "申请不存在")
        return application

    def withdraw_application(
        self, token: str, application_id: int
    ) -> Application:
        """Withdraw one's pending application; repeated withdrawal is safe."""
        def withdraw(tx, actor, now):
            application = self._read_application(tx, application_id)
            if (
                actor.role is not Role.STUDENT
                or application.student_id != actor.id
            ):
                raise BusinessError("FORBIDDEN", "只能撤回本人的申请")
            if application.status is ApplicationStatus.WITHDRAWN:
                return self._success(
                    tx, actor, "withdraw_application", application, now,
                    "already_withdrawn",
                )
            if application.status is not ApplicationStatus.PENDING:
                raise BusinessError("STATE_CONFLICT", "只能撤回待处理申请")
            self._require_one(self.repository.transition_pending(
                tx, application_id, ApplicationStatus.WITHDRAWN, now
            ))
            return self._success(
                tx, actor, "withdraw_application",
                self.repository.read_application(tx, application_id), now,
            )

        return self._execute(
            token, "withdraw_application", "application",
            str(application_id), withdraw,
        )

    def decide_application(
        self, token: str, application_id: int, decision: str,
        reason: str | None = None,
    ) -> Application:
        """Accept within quota or reject, including for closed jobs."""
        def decide(tx, actor, now):
            application = self._read_application(tx, application_id)
            job = self.jobs.read_job_context(application.job_id, tx)
            if actor.role is not Role.EMPLOYER or job.employer_id != actor.id:
                raise BusinessError("FORBIDDEN", "只能处理本人岗位的申请")
            if application.status is not ApplicationStatus.PENDING:
                raise BusinessError("STATE_CONFLICT", "申请已处理或已撤回")
            if decision not in ("accept", "reject"):
                raise BusinessError("INVALID_INPUT", "决定须为accept或reject")
            cleaned_reason = None
            if decision == "reject":
                cleaned_reason = (
                    reason.strip() if isinstance(reason, str) else ""
                )
                if not 1 <= len(cleaned_reason) <= 500:
                    raise BusinessError("INVALID_REASON", "拒绝原因须为1至500字")
                status = ApplicationStatus.REJECTED
            else:
                accepted = self.repository.count_accepted(tx, job.id)
                if accepted >= job.headcount:
                    raise BusinessError("QUOTA_FULL", "岗位录用名额已满")
                status = ApplicationStatus.ACCEPTED
            self._require_one(self.repository.transition_pending(
                tx, application_id, status, now, cleaned_reason
            ))
            return self._success(
                tx, actor, "decide_application",
                self.repository.read_application(tx, application_id), now,
            )

        return self._execute(
            token, "decide_application", "application",
            str(application_id), decide,
        )

    def query_applications(
        self, token: str, *, limit: int = 20, offset: int = 0
    ) -> list[Application]:
        """Return only one's applications or applications to one's jobs."""
        def query(tx, actor, now):
            if actor.role not in (Role.STUDENT, Role.EMPLOYER):
                raise BusinessError("FORBIDDEN", "此接口仅供学生和招聘方使用")
            if (
                type(limit) is not int or not 1 <= limit <= 100
                or type(offset) is not int
                or not 0 <= offset <= SQLITE_INTEGER_MAX
            ):
                raise BusinessError("INVALID_INPUT", "分页参数不合法")
            return self.repository.list_applications(tx, actor, limit, offset)

        return self._execute(
            token, "query_applications", "application", "list", query,
            write=False,
        )
