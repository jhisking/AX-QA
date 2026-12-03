-- v0.4: 화면 설계(화면 모델) · 업무 흐름 · 단위/통합 테스트 체크리스트 · 내장 LLM 트레이스
-- (유료 도구 Tosca 의 모델 기반 테스트 설계, LangSmith 의 트레이스·피드백을 대체하는 자체 기능, ADR-0007)

CREATE TABLE ui_screens (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    screen_code TEXT NOT NULL,                      -- 화면 ID (예: SCR-001)
    name TEXT NOT NULL,
    screen_type TEXT NOT NULL DEFAULT 'FORM',       -- FORM, LIST, DETAIL, POPUP, DASHBOARD
    menu_path TEXT,
    url TEXT,
    description TEXT,
    requirement_id INTEGER REFERENCES requirements(id),
    importance INTEGER NOT NULL DEFAULT 3,          -- 업무 중요도 1~5 (위험 기반 우선순위)
    change_frequency INTEGER NOT NULL DEFAULT 3,    -- 변경 빈도 1~5
    version INTEGER NOT NULL DEFAULT 1,             -- 항목이 바뀔 때마다 증가
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE UNIQUE INDEX ux_ui_screens_code ON ui_screens(project_id, screen_code) WHERE deleted_at IS NULL;

CREATE TABLE ui_elements (
    id INTEGER PRIMARY KEY,
    screen_id INTEGER NOT NULL REFERENCES ui_screens(id),
    sort INTEGER NOT NULL DEFAULT 0,
    element_key TEXT NOT NULL,                      -- 항목 ID (영문, 예: user_name)
    label TEXT NOT NULL,                            -- 항목명
    element_type TEXT NOT NULL,                     -- TEXT, TEXTAREA, NUMBER, DATE, EMAIL, PHONE, PASSWORD, SELECT, RADIO, CHECKBOX, FILE, BUTTON, GRID, LABEL
    required INTEGER NOT NULL DEFAULT 0,
    readonly INTEGER NOT NULL DEFAULT 0,
    min_length INTEGER,
    max_length INTEGER,
    min_value REAL,
    max_value REAL,
    format TEXT,                                    -- EMAIL, PHONE, DATE, BIZNO, RRN, URL, REGEX
    pattern TEXT,
    options_json TEXT NOT NULL DEFAULT '[]',        -- 선택 목록 / 그리드 컬럼 / 허용 확장자
    default_value TEXT,
    action TEXT,                                    -- 버튼: SAVE, SEARCH, DELETE, CANCEL, EXCEL, PRINT, APPROVE, CUSTOM
    selector TEXT,                                  -- 자동화용 위치 정보(CSS)
    description TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX ix_ui_elements_screen ON ui_elements(screen_id, sort);

CREATE TABLE business_flows (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    flow_code TEXT NOT NULL,                        -- 업무흐름 ID (예: BF-001)
    name TEXT NOT NULL,
    description TEXT,
    requirement_id INTEGER REFERENCES requirements(id),
    importance INTEGER NOT NULL DEFAULT 3,
    change_frequency INTEGER NOT NULL DEFAULT 3,
    version INTEGER NOT NULL DEFAULT 1,
    diagram_json TEXT NOT NULL DEFAULT '{"lanes":[],"nodes":[],"edges":[]}',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE UNIQUE INDEX ux_business_flows_code ON business_flows(project_id, flow_code) WHERE deleted_at IS NULL;

CREATE TABLE test_checklists (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    kind TEXT NOT NULL,                             -- UNIT, INTEGRATION
    source_type TEXT NOT NULL,                      -- SCREEN, FLOW
    source_id INTEGER NOT NULL,
    source_version INTEGER NOT NULL,
    title TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    generator_version TEXT NOT NULL,
    notes_json TEXT NOT NULL DEFAULT '[]',          -- 생성 시 경고(경로 상한 등)
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE INDEX ix_test_checklists_source ON test_checklists(project_id, source_type, source_id);

CREATE TABLE test_checklist_items (
    id INTEGER PRIMARY KEY,
    checklist_id INTEGER NOT NULL REFERENCES test_checklists(id),
    seq INTEGER NOT NULL,
    item_code TEXT NOT NULL,                        -- UT-SCR-001-001 / IT-BF-001-001
    category TEXT NOT NULL,
    target TEXT,
    check_item TEXT NOT NULL,
    precondition TEXT,
    steps TEXT,
    test_data TEXT,
    expected_result TEXT,
    priority TEXT NOT NULL DEFAULT 'MEDIUM',        -- HIGH, MEDIUM, LOW
    origin TEXT NOT NULL DEFAULT 'GENERATED',       -- GENERATED, MANUAL
    result TEXT NOT NULL DEFAULT 'NOT_RUN',         -- NOT_RUN, PASS, FAIL, NA, BLOCKED
    tester TEXT,
    tested_at TEXT,
    defect_id INTEGER REFERENCES defects(id),
    note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (checklist_id, item_code)
);

-- 내장 LLM 트레이스(LangSmith 대체). 원문은 프로젝트 설정에 따라 마스킹 후 저장, 보존기간 후 삭제
CREATE TABLE trace_runs (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    trace_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    parent_run_id TEXT,
    name TEXT NOT NULL,
    run_type TEXT NOT NULL DEFAULT 'chain',         -- llm, chain, tool, retriever, embedding, prompt, parser, agent
    status TEXT NOT NULL DEFAULT 'SUCCESS',         -- SUCCESS, ERROR
    inputs_json TEXT,
    outputs_json TEXT,
    error TEXT,
    start_time TEXT NOT NULL,
    end_time TEXT,
    latency_ms REAL,
    tokens_in INTEGER,
    tokens_out INTEGER,
    cost REAL,
    model TEXT,
    session_id TEXT,
    tags_json TEXT NOT NULL DEFAULT '[]',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    masked_items INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, run_id)
);
CREATE INDEX ix_trace_runs_trace ON trace_runs(project_id, trace_id);
CREATE INDEX ix_trace_runs_time ON trace_runs(project_id, start_time);

CREATE TABLE trace_feedback (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    trace_id TEXT NOT NULL,
    run_id TEXT,
    key TEXT NOT NULL,                              -- correctness, helpfulness, ...
    score REAL,                                     -- 0~1
    comment TEXT,
    user_id INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE INDEX ix_trace_feedback_trace ON trace_feedback(project_id, trace_id);
