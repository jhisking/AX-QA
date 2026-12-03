# 요구사항 추적표 (v0.4.0)

명세 [`AX-QA-PLATFORM-SPEC.md`](../AX-QA-PLATFORM-SPEC.md) 요구사항 → 구현 위치 → 검증(자동 테스트) → 상태.
상태: **구현**(자동 테스트로 검증) · **부분**(일부만 구현, 비고 참고) · **미구현**(후속, 화면에 활성화하지 않음).

## 4.1 인증·사용자·권한

| ID | 요구사항 | 우선 | 구현 | 검증 | 상태 |
|---|---|---|---|---|---|
| IAM-001 | 로그인/로그아웃 | P0 | `api/auth.py`, `services/users.py` | test_auth_rbac::test_unauthenticated_and_csrf, UI E2E | 구현 |
| IAM-002 | 역할 기반 권한(9개 역할) | P0 | `security/rbac.py` | test_role_permissions | 구현 |
| IAM-003 | 프로젝트 단위 접근권한·격리 | P0 | `api/common.py` require_project/load_owned | test_project_isolation | 구현 |
| IAM-004 | 사용자 초대·비활성화 | P1 | `api/admin.py` 등록(임시 비밀번호 또는 초대 링크 메일, 72h 1회용)·비활성화·세션 무효화 | test_disabled_user_session_revoked, test_invite_email_and_notification_channels, 실도구(mailpit) | 구현 |
| IAM-005 | 비밀번호 정책·잠금 | P1 | `security/passwords.py`, 5회 실패 15분 잠금, 첫 로그인 변경 강제 | test_login_failure_lockout, test_weak_password_rejected | 구현 |
| IAM-006 | SSO/LDAP/AD | P2 | `services/ldap_auth.py`(서비스 계정 검색→사용자 bind, 자동 계정 생성, 관리자 역할 제외) | test_ldap_login_creates_local_user, 실도구(OpenLDAP) | 구현 — SAML/OIDC SSO 는 후속 |
| IAM-007 | 로그인·권한 변경 감사로그 | P0 | `services/audit.py` 해시 체인 | test_audit_chain_detects_tampering | 구현 |

## 4.2 ~ 4.10 핵심 기능

| 절 | 요구사항 | 구현 | 검증 | 상태 |
|---|---|---|---|---|
| 4.2 | 프로젝트 생성·수정·종료, 코드/고객사/유형/기간/상태 | `api/projects.py` | UI E2E, test_flows | 구현 |
| 4.2 | 환경(개발/검증/스테이징/운영) | environments | test_runner_playwright(BASE_URL 전달) | 구현 |
| 4.2 | 프로젝트별 도구 연결·품질 정책·게이트·멤버 | integrations / policies / members | test_flows | 구현 |
| 4.2 | 산출물·증적 보관 정책 | `retention_until` + `services/maintenance.py` 자동 파기(1시간 주기, 법적 보존 제외, 해시·메타데이터 유지, 감사 로그) | test_retention_purge_and_legal_hold | 구현 |
| 4.3 | 품질 계획서 등록·버전 관리 | `quality_plans` 버전·승인(이전 승인본 RETIRED), 문서는 증적(SHA-256) 보관, 화면 '품질 계획서' | test_quality_plan_versions, UI E2E | 구현 |
| 4.3 | 지표·산식·목표/경고/차단 | `services/catalog.py`, quality_metrics | test_policy_versioning_and_na | 구현 |
| 4.3 | 요구사항-테스트-결함-조치-증적 추적 | `/projects/{id}/traceability` | test_manual_tests_traceability… | 구현 |
| 4.3 | 기준 변경 승인·이력 | 정책 DRAFT→승인→ACTIVE/RETIRED, 변경 사유 | test_policy_versioning_and_na | 구현 |
| 4.3 | 프로젝트 템플릿 | `services/templates.py` SI 표준·AX RAG·AI Agent·데이터 이행·빈 구성(정책+스위트+환경), 기존 프로젝트 복제 | test_project_template_and_copy, UI E2E | 구현 |
| 4.4 | 계획/스위트/케이스, 파일 가져오기, 버전 | `api/tests.py` CSV/XLSX | test_manual_tests… | 구현 |
| 4.4 | 결과 상태 PASS/FAIL/BLOCKED/SKIPPED/NOT_RUN/ERROR, 자동/수동 구분 | test_results, run_type | test_flows | 구현 |
| 4.4 | 요구사항 커버리지 | REQ_COVERAGE 지표 | test_manual_tests… | 구현 |
| 4.5 | 도구 연결 설정·상태·연결 테스트·비활성화·버전/라이선스 메모 | `api/integrations.py`, `services/integrations.py` | test_not_configured…, test_sonarqube… | 구현 |
| 4.5 | 인증정보 평문 저장 금지 | `security/crypto.py`(Fernet), 화면 재노출 없음 | test_secrets_never_exposed | 구현 — Vault/KMS 연계는 후속 |
| 4.6 | Job 생성·큐·격리 러너·수집·재계산·재시도 | `services/jobs.py`, `services/runner.py` | test_not_configured_and_job_controls, test_real_playwright_run | 구현 |
| 4.6 | idempotency·timeout·취소·동시 제한·correlation ID | 동일 | test_not_configured_and_job_controls, test_runner_timeout… | 구현 |
| 4.7 | 필수 위젯 14종 | `views/dashboard.js` | UI E2E | 구현 — 위젯은 연계 도구 결과가 있을 때 표시, 없으면 N/A |
| 4.7 | 필터: 프로젝트·기간·환경 | dashboard API | UI E2E | 구현 |
| 4.7 | 필터: 시스템·테스트 유형·도구·빌드/커밋·중요도 | 대시보드 환경·도구·커밋·테스트 유형·심각도 필터 | test_dashboard_filters_ci_and_docx, UI E2E | 구현 |
| 4.8 | 결함 등록·상태 흐름·권한별 승인·재발 | `api/defects.py` | test_full_quality_flow, test_role_permissions | 구현 |
| 4.8 | AI 결함 요약·분류·유사 결함(확정은 사람) | `services/copilot.py` | test_copilot_suggestions… | 구현 |
| 4.9 | 파일 저장·SHA-256·업로더·접근 이력·다운로드 권한 | `services/evidence.py`, `api/evidence.py` | test_evidence_pii_and_permissions | 구현 |
| 4.9 | 민감정보 탐지·마스킹, 원본/가공 구분, 감사용 내보내기 | is_raw, pii_detected, EVIDENCE_LIST 보고서 | 동일 | 구현 |
| 4.10 | 보고서 11종 | `services/reports.py` | test_full_quality_flow(11종 생성) | 구현 |
| 4.10 | PDF·XLSX·CSV·JSON | 동일 | 동일 | 구현 — DOCX 는 명세상 후속 |
| 4.10 | 기준일·환경·범위·산식·미실행·제한사항 표기 | build_data header/not_measured/limitations | test_full_quality_flow | 구현 |

## 5. AX/AI 품질

| 절 | 요구사항 | 구현 | 상태 |
|---|---|---|---|
| 5.2 | 데이터셋 필드·버전·승인·단계 분리·PII 제거 경고·변경 비교 | `api/ai.py`, ai_datasets/cases | 구현 (test_ai_dataset_lifecycle_and_compare) |
| 5.3 | 지표(정확성·관련성·충실도·Precision/Recall·환각·유해성·PII·도구 호출·Agent 성공·비용·지연) | catalog + 도구 메트릭 매핑, AI_COST_PER_QUERY·AI_TOKENS_PER_QUERY·AI_LATENCY_P95_MS·AI_ATTACK_DEFENSE_RATE | 구현 (test_ai_operational_metrics_and_attack_defense) — 단계별 지연은 후속 |
| 5.3.1 | 분모 0 → N/A, Judge 모델·버전 기록, 표본 수, 기준 변경 시 비교 불가 표시 | scoring(Wilson 95% 신뢰구간, 표본 30 미만 경고), ai_evaluations.judge_model, compare.note | 구현 |
| 5.4 | RAG 평가(Precision@K, Recall@K, MRR/NDCG, 출처 정확도, 거절 정확도) | 표준 JSON 의 retrieved/expected/cited_sources·should_refuse 로 자체 계산 + 도구 메트릭 수집 | 구현(test_rag_ranking_and_agent_trace_metrics) |
| 5.5 | Agent 평가(목표 달성·도구 순서 정확도·과도 호출·HITL 준수·무단 작업) | agent.steps 기반 LCS 순서 정확도, AGENT_EXCESSIVE_STEPS, AGENT_HITL_COMPLIANCE + Phoenix span 수집(오류율·P95·토큰) | 구현(test_rag_ranking_and_agent_trace_metrics, test_phoenix_span_collect, 실도구 Phoenix) |
| 5.6 | AI 보안 테스트(Prompt Injection·PII·권한 우회 …) | Promptfoo 레드팀 결과 수집, PII_LEAKAGE·무단 작업 지표 | 구현 — 공격 생성은 Promptfoo 레드팀에 위임(도구 재개발 금지 원칙) |

## 6. 일반 SI 품질 — 각 전문 도구 결과로 측정

| 절 | 측정 | 도구 | 상태 |
|---|---|---|---|
| 6.1/6.2 | 기능·화면·API | Playwright, JUnit(범용), Tosca(JUnit), 자체 테스트 설계(단위/통합 체크리스트) | 구현 |
| 6.3 | 코드 품질·커버리지·중복·Quality Gate | SonarQube | 구현 |
| 6.4 | P50~P99·오류율·처리량·check | k6 | 구현 |
| 6.5 | 데이터 검증 | Great Expectations | 구현 |
| 6.6 | DAST·재검증 | OWASP ZAP(재점검 자동 해결) | 구현 |

## 7. 통합 점수·게이트

| 요구사항 | 상태 |
|---|---|
| 영역 0~100 정규화, Σ(점수×가중치), 가중치 합 100 검증 | 구현 |
| 필수 보안 게이트 실패 → FAIL, 필수 미실행 → PASS 아님(HOLD), N/A ≠ 0, 재분배 정책 | 구현 (test_full_quality_flow, test_policy_versioning_and_na) |
| Critical 결함 수·미실행·표본 수 함께 표시 | 구현 |

## 9~13

| 절 | 요구사항 | 상태 |
|---|---|---|
| 9 | REST API(/api/v1) 전 항목, 표준 오류 형식, correlation ID, 페이지네이션 | 구현 — [openapi.yaml](../api/openapi.yaml) 자동 생성 |
| 10 | 메뉴 10개 그룹·주요 화면 | 구현 — '품질 계획서'·'공통 코드'·'알림 설정' 메뉴는 미제공(위 4.3, 13 참고) |
| 11.1 | AI 지원 10종 | 구현 — 테스트 케이스 초안, 실패 로그 요약, 유사 결함, 원인 후보, 보고서 초안, 테스트 데이터 후보, 지표 변화 원인 설명, 품질 위험·누락 점검(test_copilot_new_functions_usage_and_fallback, 실도구 Ollama) |
| 11.2/11.3 | 권한·데이터 등급 확인→마스킹→승인된 게이트웨이→근거 연결→사람 검토 | 구현 (외부 LLM 이중 승인, 전송 전 마스킹, 제안/승인 분리) |
| 11.4 | 모델 추상화(Provider·timeout·prompt version·data policy) | 구현 — Ollama/OpenAI 호환, 토큰·비용 추적(llm_usage), 분당 요청 한도, 대체 모델 |
| 12.1 | TLS·암호화·RBAC·입력검증·CSRF/XSS/SQLi 방어·감사 위변조 방지 | 구현 — TLS 는 리버스 프록시에서 종료(운영 가이드) |
| 12.1 | 관리자 MFA, API rate limiting, SBOM | 구현 — TOTP(RFC 6238) MFA·관리자 필수 정책, 사용자·IP 요청 제한, CycloneDX SBOM(릴리스 첨부) |
| 12.3 | Health/Readiness, 백업/복구, 마이그레이션, 작업 큐 모니터링 | 구현 (`/healthz`, `/readyz`, `axqa backup/restore`, 시스템 상태 화면) |
| 13 | 플랫폼 내 알림, 중복 방지 | 구현 |
| 13 | 이메일·Webhook 채널, 사용자별 구독 설정 | 구현 — SMTP·프로젝트 Webhook(HMAC 서명)·발송 대기열 재시도, 사용자별 이벤트×채널 구독(실도구 mailpit·Webhook 수신) |

## 참고 자료(AX 전환 QA 솔루션 TOP 3) 반영

| 자료 항목 | 구현 | 검증 |
|---|---|---|
| 4장 핵심 지표: AI 답변 정확도·RAG 근거 충실도·업무 성공률·P95 응답시간·AI 보안 공격 방어율 | 대시보드 'AX 핵심 지표' | test_ai_operational_metrics_and_attack_defense |
| 4장 표: 개인정보 유출 탐지·질문당 AI 비용(Token)·회귀 테스트 통과율 | PII_LEAKAGE, AI_COST_PER_QUERY, AI_TOKENS_PER_QUERY, FUNC_PASS_RATE | 동일, test_full_quality_flow |
| 3장 통합 대시보드: 품질점수·결함률·AI 정확도·보안·성능·테스트 진척률 | 대시보드 KPI(테스트 진척률·결함률 추가) | test_progress_and_defect_rate |
| 3장 자동화 실행·결과 수집(Jenkins/GitLab CI/Python/API) | 프로젝트 CI 토큰, tools/axqa_ci.py, 예시 파이프라인 | test_ci_token_scope_and_gate, test_ci_client_script |
| 3장 품질 판정·조치(경고·결함 등록·재검증·배포 승인 통제) | 게이트 API(`/projects/{id}/gate`), 결함 재검증 재실행 | 동일 |
| 5장 폐쇄망 우선·로컬 LLM, LangSmith 조건 검토 | 오프라인 설치, Ollama/vLLM, 라이선스 검토표 | 릴리스 오프라인 설치 검증 |
| 7장 플랫폼 기능 10종 | 위 표 및 4~11장 항목 | - |

## 15.2 핵심 인수 시나리오 ↔ 자동 테스트

| # | 시나리오 | 자동 테스트 |
|---|---|---|
| 1 | 관리자가 사용자 등록·QA 역할 부여 | test_auth_rbac (make_user) |
| 2 | QA 담당자 프로젝트 생성 | test_project_isolation |
| 3 | 개발·검증 환경 등록 | test_real_playwright_run_end_to_end, UI E2E |
| 4 | Playwright 연결 등록·연결 테스트 | test_real_playwright_run_end_to_end |
| 5 | Job 실행·Runner 가 실제 테스트 수행 | test_real_playwright_run_end_to_end (실제 Chromium) |
| 6 | 결과 파일 수집·저장 | 동일 |
| 7 | 실패 테스트 → 결함 생성 | test_full_quality_flow, test_real_playwright… |
| 8 | 결함 수정·재검증 | test_full_quality_flow, test_real_playwright… (재실행 작업 등록) |
| 9 | SonarQube 결과 수집 | test_sonarqube_collect_and_webhook (API 모의 서버) |
| 10 | k6 결과 수집 | test_full_quality_flow |
| 11 | Promptfoo/DeepEval AI 평가셋 실행 | test_full_quality_flow, test_ai_dataset_lifecycle… (결과 수집) |
| 12 | Phoenix Trace 와 평가 결과 연결 | test_full_quality_flow (trace 링크) |
| 13 | 보안 스캔 결과 수집 | test_full_quality_flow (ZAP JSON/XML) |
| 14 | 품질 지표·게이트 계산 | test_full_quality_flow, test_policy_versioning_and_na |
| 15 | 종합 품질 보고서 | test_full_quality_flow (4개 형식) |
| 16 | 감사 사용자 증적·이력 조회 | test_role_permissions(VIEWER), UI E2E |

## 유료 도구 대체 기능 — 테스트 설계·LLM 트레이스 (v0.4.0, ADR-0007)

| ID | 요구사항 | 구현 | 검증 | 상태 |
|---|---|---|---|---|
| TD-001 | UI 설계 지원: 화면 모델(항목·규칙) 정의, 와이어프레임 미리보기 | `services/design.py`, `api/design.py`, 화면 '화면 설계' | test_screen_scan_and_unit_checklist, UI E2E | 구현 |
| TD-002 | 화면 HTML 스캔으로 항목 자동 추출(Tosca XScan 대체) | `checklist_rules.scan_html` | test_screen_scan_and_unit_checklist, UI E2E | 구현 |
| TD-003 | 단위테스트 체크리스트 자동 작성(경계값·동등분할·오류 추측·위험 기반 우선순위) | `checklist_rules.generate_unit_checklist` | test_screen_scan_and_unit_checklist | 구현 |
| TD-004 | 업무 흐름 그리기(레인·단계·판단·연계·화면, 끌기·연결·검증) | 화면 '업무 흐름'(SVG 편집기), `flow_rules.validate` | test_business_flow_integration_checklist, UI E2E(끌기·연결) | 구현 |
| TD-005 | 통합테스트 체크리스트 자동 작성(경로·분기·연계·이관·종료·동시 처리) | `flow_rules.generate_integration_checklist` | test_business_flow_integration_checklist | 구현 |
| TD-006 | 엑셀 산출물: 단위/통합 체크리스트(개별·전체), 화면정의서, 업무흐름 정의서 — 표지·개정이력·요약 수식 | `services/deliverables.py` | test_checklist_results_metrics_and_excel_roundtrip, test_screen_definition_excel_roundtrip, UI E2E(다운로드) | 구현 |
| TD-007 | 엑셀로 결과 입력 후 가져오기, 화면정의서 엑셀 가져오기 | `import_checklist_results`, `import_screens` | 동일 | 구현 |
| TD-008 | 체크리스트 버전·결과 이어받기, 결과 → 품질 지표, 결함 연결, 테스트 케이스 변환 | `design.py` | test_screen_scan…, test_checklist_results… | 구현 |
| TD-009 | 모델 → 자동화 스크립트(Playwright 초안) | `checklist_rules.playwright_draft` | test_playwright_draft_runs_with_real_browser(실제 Chromium 6건 통과) | 구현 |
| TD-010 | 권한·프로젝트 격리·감사 | `load_owned`, audit | test_design_permissions_and_isolation | 구현 |
| LT-001 | LLM 트레이스 수집(REST·SDK, 토큰 인증), 실행 트리 | `services/traces.py`, `tools/axqa_trace.py` | test_builtin_traces_api, test_trace_sdk_with_project_token, 실도구 통합 | 구현 |
| LT-002 | 사람 피드백, 트레이스 → 평가 데이터셋 | `traces.add_feedback`, `traces.to_dataset` | test_builtin_traces_api, UI E2E | 구현 |
| LT-003 | 기간 요약 → AI 오류율·P95·질문당 토큰/비용 지표 | `traces.summarize` | test_builtin_traces_api, 실도구 통합 | 구현 |
| LT-004 | 원문 마스킹(해제는 승인 권한)·보존기간 삭제 | `traces.ingest_runs`, `traces.purge_expired` | test_builtin_traces_api | 구현 |

> 범위 밖(ADR-0007): 데스크톱/SAP 화면 자동화·녹화 재생(Tosca), 대규모 실시간 관측 대시보드(LangSmith) — 웹은 Playwright, 관측은 Phoenix 연계로 대응.

## 실제 도구 통합 테스트 (v0.3.0)

`.github/workflows/integration-real.yml` 이 실제 도구를 컨테이너·CLI 로 띄우고 `tests/integration_real/run.py` 가 AX-QA 서버를 **API 로만** 조작해 끝까지 검증한다(14단계 모두 PASS).

| 도구 | 검증 버전 | 확인 내용 |
|---|---|---|
| k6 | v2.4.0 | 러너 실행 → P95·오류율 측정값 |
| promptfoo | 0.127.0 | echo 공급자 eval → AI 통과율 66.7%(3건 중 2건) |
| DeepEval | 4.3.7 | 사용자 정의 지표 test run → 통과율 66.7% |
| Great Expectations | 1.25.0 | 검증 정의 실행 → 기대치 2/4 |
| SonarQube Community | 26.11 | 실제 분석 후 API 수집(품질 게이트 등) |
| OWASP ZAP | 2.17.1 | spider·passive scan 경고 수집 |
| Arize Phoenix | latest(인증 사용) | OTLP span 8건 적재 → REST 수집 → 오류율 12.5%·P95 |
| OpenLDAP | osixia 1.5.0 | 디렉터리 로그인·계정 자동 생성 |
| mailpit(SMTP) | latest | 테스트 메일·초대 메일·초대 수락 |
| Webhook 수신기 | - | 발송·HMAC 서명 검증 |
| Ollama | qwen2.5:0.5b | Copilot 위험 점검, 토큰·사용량 기록 |

> 미검증: LangSmith·Tosca 원 제품(유료 — 결과 파일·모의 서버로 검증). 대신 v0.4.0 부터 자체 대체 기능(내장 트레이스 SDK, 테스트 설계·체크리스트·엑셀 산출물)을 실도구 통합 테스트에서 실제 HTTP 로 검증한다.
