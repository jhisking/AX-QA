-- v0.3: 알림 채널·구독, 사용자 초대, MFA, LDAP, 품질 계획서, 보존 파기, LLM 사용량
ALTER TABLE users ADD COLUMN auth_source TEXT NOT NULL DEFAULT 'LOCAL';      -- LOCAL, LDAP
ALTER TABLE users ADD COLUMN totp_secret_ref TEXT;
ALTER TABLE users ADD COLUMN mfa_enabled INTEGER NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN mfa_last_step INTEGER;

CREATE TABLE user_invites (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

-- 사용자별 알림 구독(이벤트 × 채널). 행이 없으면 기본값(플랫폼 내 알림 ON, 이메일 OFF)
CREATE TABLE notification_prefs (
    user_id INTEGER NOT NULL REFERENCES users(id),
    event_type TEXT NOT NULL,
    in_app INTEGER NOT NULL DEFAULT 1,
    email INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, event_type)
);

-- 외부 채널(이메일·Webhook) 발송 대기열. 워커가 재시도하며 발송한다.
CREATE TABLE notification_outbox (
    id INTEGER PRIMARY KEY,
    channel TEXT NOT NULL,                          -- EMAIL, WEBHOOK
    target TEXT NOT NULL,                           -- 이메일 주소 또는 URL
    project_id INTEGER,
    event_type TEXT,
    subject TEXT,
    body TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'PENDING',         -- PENDING, SENT, FAILED
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT
);
CREATE INDEX ix_outbox_status ON notification_outbox(status, next_attempt_at);

CREATE TABLE quality_plans (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    title TEXT NOT NULL,
    version INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'DRAFT',           -- DRAFT, APPROVED, RETIRED
    summary TEXT,
    change_reason TEXT,
    evidence_id INTEGER REFERENCES evidence(id),
    created_by INTEGER REFERENCES users(id),
    approved_by INTEGER REFERENCES users(id),
    approved_at TEXT,
    created_at TEXT NOT NULL
);

ALTER TABLE evidence ADD COLUMN purged_at TEXT;

ALTER TABLE ai_suggestions ADD COLUMN tokens_in INTEGER;
ALTER TABLE ai_suggestions ADD COLUMN tokens_out INTEGER;
ALTER TABLE ai_suggestions ADD COLUMN cost REAL;

CREATE TABLE llm_usage (
    id INTEGER PRIMARY KEY,
    project_id INTEGER,
    purpose TEXT,
    provider TEXT,
    model TEXT,
    tokens_in INTEGER,
    tokens_out INTEGER,
    cost REAL,
    latency_ms INTEGER,
    ok INTEGER NOT NULL,
    fallback INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
