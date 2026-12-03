-- CI/CD(Jenkins, GitLab CI) 연동용 프로젝트 API 토큰.
-- 토큰 원문은 저장하지 않고 SHA-256 해시만 보관한다. 권한은 결과 업로드·실행·조회·게이트 확인으로 제한된다.
CREATE TABLE api_tokens (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    name TEXT NOT NULL,
    token_prefix TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    expires_at TEXT,
    last_used_at TEXT,
    revoked_at TEXT
);
CREATE INDEX ix_api_tokens_project ON api_tokens(project_id);
