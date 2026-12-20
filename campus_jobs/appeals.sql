-- Additive migration for both new and existing Campus Jobs databases.
CREATE TABLE IF NOT EXISTS account_appeals (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    disable_event INTEGER REFERENCES audit_logs(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL CHECK(length(trim(reason)) BETWEEN 1 AND 500),
    submitted_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
    reviewer_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
    reviewed_at TEXT,
    reply TEXT NOT NULL DEFAULT '' CHECK(length(reply)<=500),
    CHECK((status='pending' AND reviewer_id IS NULL AND reviewed_at IS NULL AND reply='')
       OR (status<>'pending' AND reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL
           AND reviewer_id<>user_id AND (status='approved' OR length(trim(reply))>0)))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_pending_appeal
    ON account_appeals(user_id) WHERE status='pending';
CREATE INDEX IF NOT EXISTS idx_appeal_history ON account_appeals(user_id,disable_event,id);
