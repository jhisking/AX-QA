-- AX-QA Platform 초기 스키마 (명세서 8장 기반)
-- 시각 컬럼은 ISO 8601 UTC 문자열, JSON 컬럼은 *_json 접미사.
-- 삭제는 deleted_at 논리 삭제를 우선한다.

-- ===== 사용자·권한 =====
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT,
    sso_subject TEXT,
    display_name TEXT NOT NULL,
    email TEXT,
    status TEXT NOT NULL DEFAULT 'ACTIVE',          -- ACTIVE, DISABLED
    must_change_password INTEGER NOT NULL DEFAULT 0,
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    password_changed_at TEXT,
    last_login_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE roles (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT
);

CREATE TABLE permissions (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    description TEXT
);

CREATE TABLE role_permissions (
    role_id INTEGER NOT NULL REFERENCES roles(id),
    permission_id INTEGER NOT NULL REFERENCES permissions(id),
    PRIMARY KEY (role_id, permission_id)
);

-- 플랫폼 수준 역할(예: PLATFORM_ADMIN, 프로젝트 생성 가능한 QA_ENGINEER)
CREATE TABLE user_roles (
    user_id INTEGER NOT NULL REFERENCES users(id),
    role_id INTEGER NOT NULL REFERENCES roles(id),
    PRIMARY KEY (user_id, role_id)
);

-- ===== 프로젝트 =====
CREATE TABLE projects (
    id INTEGER PRIMARY KEY,
    project_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    customer_name TEXT,
    project_type TEXT NOT NULL,                     -- SI, AX, RAG, AGENT, DATA, CLOUD, OPERATION
    description TEXT,
    start_date TEXT,
    end_date TEXT,
    status TEXT NOT NULL DEFAULT 'ACTIVE',          -- PLANNED, ACTIVE, CLOSED
    evidence_retention_days INTEGER NOT NULL DEFAULT 1825,
    settings_json TEXT NOT NULL DEFAULT '{}',       -- copilot_enabled, llm_external_allowed 등
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE project_members (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    role_id INTEGER NOT NULL REFERENCES roles(id),
    joined_at TEXT NOT NULL,
    UNIQUE (project_id, user_id)
);

CREATE TABLE environments (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    name TEXT NOT NULL,
    base_url TEXT,
    environment_type TEXT NOT NULL,                 -- DEV, TEST, STAGING, PROD
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

-- ===== 비밀정보 =====
CREATE TABLE secrets (
    id INTEGER PRIMARY KEY,
    ref TEXT NOT NULL UNIQUE,
    ciphertext TEXT NOT NULL,
    created_at TEXT NOT NULL,
    rotated_at TEXT
);

-- ===== 외부 도구 연계 =====
CREATE TABLE tool_integrations (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    tool_type TEXT NOT NULL,
    display_name TEXT NOT NULL,
    endpoint TEXT,
    credential_secret_ref TEXT,
    config_json TEXT NOT NULL DEFAULT '{}',
    tool_version TEXT,
    connection_status TEXT NOT NULL DEFAULT 'NOT_CONFIGURED', -- NOT_CONFIGURED, UNKNOWN, CONNECTED, ERROR, DISABLED
    last_checked_at TEXT,
    last_error TEXT,
    last_success_run_at TEXT,
    environment_id INTEGER REFERENCES environments(id),
    enabled INTEGER NOT NULL DEFAULT 1,
    license_note TEXT,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

-- ===== 품질 정책 =====
CREATE TABLE quality_policies (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    version INTEGER NOT NULL,
    policy_name TEXT NOT NULL,
    template_code TEXT,
    status TEXT NOT NULL DEFAULT 'DRAFT',          -- DRAFT, ACTIVE, RETIRED
    na_redistribution INTEGER NOT NULL DEFAULT 1,  -- 1: N/A 영역 가중치를 측정된 영역에 재분배
    effective_from TEXT,
    change_reason TEXT,
    created_by INTEGER REFERENCES users(id),
    approved_by INTEGER REFERENCES users(id),
    approved_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, version)
);

CREATE TABLE quality_areas (
    id INTEGER PRIMARY KEY,
    policy_id INTEGER NOT NULL REFERENCES quality_policies(id),
    area_code TEXT NOT NULL,
    weight REAL NOT NULL,
    UNIQUE (policy_id, area_code)
);

CREATE TABLE quality_metrics (
    id INTEGER PRIMARY KEY,
    policy_id INTEGER NOT NULL REFERENCES quality_policies(id),
    metric_code TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    category TEXT NOT NULL,                         -- area_code
    direction TEXT NOT NULL,                        -- HIGHER, LOWER
    unit TEXT,
    formula_definition TEXT NOT NULL,
    target_value REAL NOT NULL,
    warning_value REAL NOT NULL,
    blocking_value REAL NOT NULL,
    weight REAL NOT NULL DEFAULT 1,
    mandatory INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    UNIQUE (policy_id, metric_code)
);

-- ===== 요구사항·테스트 =====
CREATE TABLE requirements (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    requirement_key TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    priority TEXT NOT NULL DEFAULT 'MEDIUM',
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    source_reference TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    UNIQUE (project_id, requirement_key)
);

CREATE TABLE test_suites (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    name TEXT NOT NULL,
    test_type TEXT NOT NULL,                        -- FUNCTIONAL, API, UI, INTEGRATION, REGRESSION, PERFORMANCE, SECURITY, DATA, LLM, RAG, AGENT
    description TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    integration_id INTEGER REFERENCES tool_integrations(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE test_cases (
    id INTEGER PRIMARY KEY,
    suite_id INTEGER NOT NULL REFERENCES test_suites(id),
    case_key TEXT NOT NULL,
    title TEXT NOT NULL,
    precondition TEXT,
    steps_json TEXT NOT NULL DEFAULT '[]',
    input_data TEXT,
    expected_result TEXT,
    priority TEXT NOT NULL DEFAULT 'MEDIUM',        -- CRITICAL, HIGH, MEDIUM, LOW
    mandatory INTEGER NOT NULL DEFAULT 1,
    automation_type TEXT NOT NULL DEFAULT 'MANUAL', -- MANUAL, AUTOMATED
    external_key TEXT,                              -- 자동화 결과와 매칭할 외부 테스트 이름/ID
    requirement_id INTEGER REFERENCES requirements(id),
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    UNIQUE (suite_id, case_key)
);

CREATE TABLE test_runs (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    suite_id INTEGER REFERENCES test_suites(id),
    environment_id INTEGER REFERENCES environments(id),
    tool_integration_id INTEGER REFERENCES tool_integrations(id),
    job_id INTEGER,
    run_type TEXT NOT NULL,                         -- AUTOMATED, MANUAL, IMPORTED
    tool_type TEXT,
    tool_version TEXT,
    external_run_id TEXT,
    status TEXT NOT NULL,                           -- RUNNING, COMPLETED, ERROR
    summary_json TEXT NOT NULL DEFAULT '{}',
    raw_result_ref INTEGER,                         -- evidence.id
    started_at TEXT,
    completed_at TEXT,
    triggered_by INTEGER REFERENCES users(id),
    commit_sha TEXT,
    correlation_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE test_results (
    id INTEGER PRIMARY KEY,
    test_run_id INTEGER NOT NULL REFERENCES test_runs(id),
    test_case_id INTEGER REFERENCES test_cases(id),
    case_name TEXT NOT NULL,
    result_status TEXT NOT NULL,                    -- PASS, FAIL, BLOCKED, SKIPPED, NOT_RUN, ERROR
    actual_result TEXT,
    duration_ms INTEGER,
    error_summary TEXT,
    browser TEXT,
    raw_result_ref INTEGER,
    executed_by INTEGER REFERENCES users(id),
    executed_at TEXT
);

-- ===== AI 평가 =====
CREATE TABLE ai_datasets (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    name TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    category TEXT NOT NULL DEFAULT 'LLM',          -- LLM, RAG, AGENT, SECURITY
    stage TEXT NOT NULL DEFAULT 'DEV',             -- DEV, VALIDATION, PROD
    description TEXT,
    approval_status TEXT NOT NULL DEFAULT 'DRAFT', -- DRAFT, APPROVED, RETIRED
    approved_by INTEGER REFERENCES users(id),
    owner_id INTEGER REFERENCES users(id),
    parent_dataset_id INTEGER REFERENCES ai_datasets(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE ai_dataset_cases (
    id INTEGER PRIMARY KEY,
    dataset_id INTEGER NOT NULL REFERENCES ai_datasets(id),
    case_key TEXT NOT NULL,
    input_json TEXT NOT NULL,
    expected_output TEXT,
    reference_context TEXT,
    expected_sources_json TEXT NOT NULL DEFAULT '[]',
    risk_level TEXT NOT NULL DEFAULT 'MEDIUM',
    tags_json TEXT NOT NULL DEFAULT '[]',
    pii_flag INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (dataset_id, case_key)
);

CREATE TABLE ai_evaluations (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    dataset_id INTEGER REFERENCES ai_datasets(id),
    dataset_version INTEGER,
    tool_integration_id INTEGER REFERENCES tool_integrations(id),
    job_id INTEGER,
    environment_id INTEGER REFERENCES environments(id),
    model_provider TEXT,
    model_name TEXT,
    model_version TEXT,
    prompt_version TEXT,
    evaluator TEXT,                                 -- promptfoo, deepeval, phoenix, manual
    evaluator_version TEXT,
    judge_model TEXT,                               -- LLM-as-a-Judge 모델명(사용 시)
    status TEXT NOT NULL,
    summary_json TEXT NOT NULL DEFAULT '{}',
    raw_result_ref INTEGER,
    started_at TEXT,
    completed_at TEXT,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE ai_evaluation_results (
    id INTEGER PRIMARY KEY,
    evaluation_id INTEGER NOT NULL REFERENCES ai_evaluations(id),
    dataset_case_id INTEGER REFERENCES ai_dataset_cases(id),
    case_key TEXT,
    input_text TEXT,
    actual_output TEXT,
    expected_output TEXT,
    metric_code TEXT NOT NULL,
    score REAL,
    threshold REAL,
    passed INTEGER,
    reason TEXT,
    scoring_method TEXT,                            -- RULE, LLM_JUDGE, HUMAN
    trace_ref TEXT,
    raw_result_ref INTEGER
);

-- ===== 공통 측정값·점검 결과 =====
-- 모든 도구 결과는 이 표준 측정값으로 변환되어 점수 계산에 쓰인다(명세 0장 규칙 6).
CREATE TABLE measurements (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    metric_code TEXT NOT NULL,
    value REAL NOT NULL,
    numerator REAL,
    denominator REAL,
    unit TEXT,
    formula TEXT,
    tool_type TEXT,
    tool_version TEXT,
    tool_integration_id INTEGER REFERENCES tool_integrations(id),
    source_type TEXT NOT NULL,                      -- TEST_RUN, AI_EVALUATION, JOB, PLATFORM
    source_id INTEGER,
    group_key TEXT NOT NULL,                        -- 집계 단위(도구 연계/스위트). 그룹별 최신값을 사용
    dataset_version TEXT,
    environment_id INTEGER REFERENCES environments(id),
    commit_sha TEXT,
    measured_at TEXT NOT NULL
);
CREATE INDEX ix_measurements_project_metric ON measurements(project_id, metric_code, measured_at);

CREATE TABLE findings (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    tool_integration_id INTEGER REFERENCES tool_integrations(id),
    tool_type TEXT NOT NULL,
    category TEXT NOT NULL,                         -- SECURITY, CODE, DATA
    fingerprint TEXT NOT NULL,
    rule_id TEXT,
    title TEXT NOT NULL,
    severity TEXT NOT NULL,                         -- CRITICAL, HIGH, MEDIUM, LOW, INFO
    confidence TEXT,
    cwe TEXT,
    location TEXT,                                  -- 민감정보 제거된 URL/파일
    evidence_text TEXT,
    solution TEXT,
    status TEXT NOT NULL DEFAULT 'OPEN',            -- OPEN, RESOLVED, ACCEPTED_RISK, FALSE_POSITIVE
    first_seen_job_id INTEGER,
    last_seen_job_id INTEGER,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    resolved_at TEXT,
    UNIQUE (project_id, tool_integration_id, fingerprint)
);

-- ===== 결함 =====
CREATE TABLE defects (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    defect_key TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    reproduction_steps TEXT,
    severity TEXT NOT NULL,                         -- CRITICAL, HIGH, MEDIUM, LOW
    priority TEXT NOT NULL DEFAULT 'P2',            -- P1, P2, P3
    status TEXT NOT NULL DEFAULT 'OPEN',
    environment_id INTEGER REFERENCES environments(id),
    version_found TEXT,
    assignee_id INTEGER REFERENCES users(id),
    target_date TEXT,
    related_test_result_id INTEGER REFERENCES test_results(id),
    related_requirement_id INTEGER REFERENCES requirements(id),
    related_job_id INTEGER,
    related_finding_id INTEGER REFERENCES findings(id),
    root_cause TEXT,
    resolution TEXT,
    recurrence INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    closed_at TEXT,
    deleted_at TEXT,
    UNIQUE (project_id, defect_key)
);

CREATE TABLE defect_history (
    id INTEGER PRIMARY KEY,
    defect_id INTEGER NOT NULL REFERENCES defects(id),
    from_status TEXT,
    to_status TEXT,
    changes_json TEXT NOT NULL DEFAULT '{}',
    note TEXT,
    actor_id INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

-- ===== 증적 =====
CREATE TABLE evidence (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    entity_type TEXT NOT NULL,                      -- PROJECT, TEST_RUN, TEST_RESULT, DEFECT, JOB, AI_EVALUATION, REPORT
    entity_id INTEGER,
    file_name TEXT NOT NULL,
    storage_key TEXT NOT NULL,
    mime_type TEXT,
    file_size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    classification TEXT NOT NULL DEFAULT 'INTERNAL', -- PUBLIC, INTERNAL, CONFIDENTIAL, SENSITIVE
    is_raw INTEGER NOT NULL DEFAULT 0,              -- 1: 도구 원본 결과, 0: 가공/수동
    pii_detected INTEGER NOT NULL DEFAULT 0,
    description TEXT,
    uploaded_by INTEGER REFERENCES users(id),
    retention_until TEXT,
    created_at TEXT NOT NULL,
    deleted_at TEXT
);

-- ===== 품질 스냅샷 =====
CREATE TABLE quality_snapshots (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    policy_id INTEGER REFERENCES quality_policies(id),
    policy_version INTEGER,
    environment_id INTEGER REFERENCES environments(id),
    period_start TEXT,
    period_end TEXT NOT NULL,
    total_score REAL,
    gate_status TEXT NOT NULL,                      -- PASS, WARN, FAIL, HOLD, NO_DATA
    metrics_json TEXT NOT NULL,
    trigger TEXT,
    calculated_by INTEGER REFERENCES users(id),
    calculated_at TEXT NOT NULL
);

-- ===== 작업(Job) =====
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    job_type TEXT NOT NULL,                         -- TOOL_RUN, TOOL_COLLECT, RESULT_IMPORT, REPORT, CONNECTION_TEST
    tool_integration_id INTEGER REFERENCES tool_integrations(id),
    environment_id INTEGER REFERENCES environments(id),
    payload_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 5,
    idempotency_key TEXT,
    retry_count INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 0,
    timeout_sec INTEGER NOT NULL DEFAULT 1800,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    scheduled_at TEXT,
    started_at TEXT,
    heartbeat_at TEXT,
    completed_at TEXT,
    error_message TEXT,
    log_evidence_id INTEGER,
    correlation_id TEXT NOT NULL,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_jobs_idempotency ON jobs(project_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX ix_jobs_status ON jobs(status, scheduled_at);

-- ===== 보고서 =====
CREATE TABLE reports (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    report_type TEXT NOT NULL,
    format TEXT NOT NULL,                           -- PDF, XLSX, CSV, JSON
    title TEXT NOT NULL,
    params_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL,                           -- QUEUED, RUNNING, SUCCEEDED, FAILED
    job_id INTEGER,
    evidence_id INTEGER REFERENCES evidence(id),
    error_message TEXT,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    completed_at TEXT
);

-- ===== AI Copilot 제안 =====
CREATE TABLE ai_suggestions (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    suggestion_type TEXT NOT NULL,                  -- TEST_CASE_DRAFT, FAILURE_SUMMARY, DEFECT_ANALYSIS, REPORT_DRAFT
    entity_type TEXT,
    entity_id INTEGER,
    status TEXT NOT NULL DEFAULT 'PROPOSED',        -- PROPOSED, ACCEPTED, REJECTED, ERROR
    content_json TEXT NOT NULL DEFAULT '{}',
    sources_json TEXT NOT NULL DEFAULT '[]',
    provider TEXT,
    model_name TEXT,
    prompt_version TEXT,
    masked_items INTEGER NOT NULL DEFAULT 0,
    input_sha256 TEXT,
    error_message TEXT,
    requested_by INTEGER REFERENCES users(id),
    reviewed_by INTEGER REFERENCES users(id),
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);

-- ===== 알림 =====
CREATE TABLE notifications (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    project_id INTEGER REFERENCES projects(id),
    event_type TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT,
    link TEXT,
    dedup_key TEXT,
    read_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, dedup_key)
);

-- ===== 시스템 설정 =====
CREATE TABLE system_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_by INTEGER REFERENCES users(id),
    updated_at TEXT NOT NULL
);

-- ===== 감사 로그 (해시 체인으로 위변조 탐지) =====
CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER,
    actor_name TEXT,
    project_id INTEGER,
    action TEXT NOT NULL,
    resource_type TEXT,
    resource_id TEXT,
    result TEXT NOT NULL DEFAULT 'SUCCESS',
    detail_json TEXT NOT NULL DEFAULT '{}',
    before_hash TEXT,
    after_hash TEXT,
    ip_address TEXT,
    correlation_id TEXT,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX ix_audit_project ON audit_logs(project_id, created_at);
