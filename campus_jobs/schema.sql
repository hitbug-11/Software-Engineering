-- 校园兼职信息管理平台：实验五数据库结构设计
-- 每个数据库连接都应启用外键；时间字段由服务端校验后统一写入
-- Asia/Shanghai 的 YYYY-MM-DD HH:MM:SS 字符串；报酬单位为分。
PRAGMA foreign_keys = ON;
BEGIN;
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE CHECK(length(username) BETWEEN 3 AND 32 AND username NOT GLOB '*[^A-Za-z0-9_]*'),
    password_hash TEXT NOT NULL CHECK(length(password_hash) > 0),
    role TEXT NOT NULL CHECK(role IN ('student','employer','admin')),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
    display_name TEXT CHECK(display_name IS NULL OR length(display_name) BETWEEN 1 AND 50),
    contact TEXT CHECK(contact IS NULL OR length(contact) BETWEEN 5 AND 50),
    created_at TEXT NOT NULL CHECK(length(created_at)=19)
);
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY,
    employer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 50),
    content TEXT NOT NULL CHECK(length(trim(content)) BETWEEN 1 AND 1000),
    location TEXT NOT NULL CHECK(length(trim(location)) BETWEEN 1 AND 100),
    starts_at TEXT NOT NULL CHECK(length(starts_at)=19),
    ends_at TEXT NOT NULL CHECK(length(ends_at)=19),
    wage_cents INTEGER NOT NULL CHECK(typeof(wage_cents)='integer' AND wage_cents BETWEEN 0 AND 9999999),
    pay_unit TEXT NOT NULL CHECK(pay_unit IN ('hour','day')),
    headcount INTEGER NOT NULL CHECK(typeof(headcount)='integer' AND headcount BETWEEN 1 AND 999),
    deadline TEXT NOT NULL CHECK(length(deadline)=19),
    status TEXT NOT NULL DEFAULT 'pending_review' CHECK(status IN ('pending_review','approved','rejected','closed')),
    submitted_at TEXT NOT NULL CHECK(length(submitted_at)=19),
    closed_at TEXT CHECK(closed_at IS NULL OR length(closed_at)=19),
    close_reason TEXT,
    CHECK(submitted_at < deadline AND deadline < starts_at AND starts_at < ends_at),
    CHECK((status='closed' AND closed_at IS NOT NULL AND closed_at>=submitted_at AND close_reason IS NOT NULL AND length(trim(close_reason)) BETWEEN 1 AND 500)
       OR (status<>'closed' AND closed_at IS NULL AND close_reason IS NULL))
);
CREATE TABLE applications (
    id INTEGER PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','rejected','withdrawn')),
    submitted_at TEXT NOT NULL CHECK(length(submitted_at)=19),
    processed_at TEXT CHECK(processed_at IS NULL OR length(processed_at)=19),
    decision_reason TEXT,
    updated_at TEXT NOT NULL CHECK(length(updated_at)=19),
    UNIQUE(student_id, job_id),
    CHECK(updated_at>=submitted_at),
    CHECK(processed_at IS NULL OR (processed_at>=submitted_at AND processed_at<=updated_at)),
    CHECK((status IN ('pending','withdrawn') AND processed_at IS NULL AND decision_reason IS NULL)
       OR (status='accepted' AND processed_at IS NOT NULL AND decision_reason IS NULL)
       OR (status='rejected' AND processed_at IS NOT NULL AND decision_reason IS NOT NULL AND length(trim(decision_reason)) BETWEEN 1 AND 500))
);
CREATE TABLE job_reviews (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE RESTRICT,
    reviewer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    decision TEXT NOT NULL CHECK(decision IN ('approve','reject')),
    reason TEXT,
    reviewed_at TEXT NOT NULL CHECK(length(reviewed_at)=19),
    CHECK(decision<>'reject' OR (reason IS NOT NULL AND length(trim(reason)) BETWEEN 1 AND 500))
);
CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
    action TEXT NOT NULL CHECK(length(trim(action))>0),
    object_type TEXT NOT NULL CHECK(object_type IN ('user','job','application','session')),
    object_ref TEXT NOT NULL CHECK(length(object_ref)>0),
    result TEXT NOT NULL CHECK(result IN ('success','failure')),
    detail TEXT,
    created_at TEXT NOT NULL CHECK(length(created_at)=19)
);
CREATE INDEX idx_jobs_employer ON jobs(employer_id);
CREATE INDEX idx_jobs_visible ON jobs(status, deadline);
CREATE INDEX idx_applications_job_status ON applications(job_id, status);
CREATE INDEX idx_reviews_job_time ON job_reviews(job_id, reviewed_at);
CREATE INDEX idx_reviews_reviewer ON job_reviews(reviewer_id);
CREATE INDEX idx_logs_actor_time ON audit_logs(actor_id, created_at);
CREATE INDEX idx_logs_object_time ON audit_logs(object_type, object_ref, created_at);
COMMIT;
