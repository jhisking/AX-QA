# 요구사항 추적표 (v0.1.0)

명세 [`AX-QA-PLATFORM-SPEC.md`](../AX-QA-PLATFORM-SPEC.md) 요구사항 → 구현 위치 → 검증(자동 테스트) → 상태.
상태: **구현**(자동 테스트로 검증) · **부분**(일부만 구현, 비고 참고) · **미구현**(후속, 화면에 활성화하지 않음).

## 4.1 인증·사용자·권한

| ID | 요구사항 | 우선 | 구현 | 검증 | 상태 |
|---|---|---|---|---|---|
| IAM-001 | 로그인/로그아웃 | P0 | `api/auth.py`, `services/users.py` | test_auth_rbac::test_unauthenticated_and_csrf, UI E2E | 구현 |
| IAM-002 | 역할 기반 권한(9개 역할) | P0 | `security/rbac.py` | test_role_permissions | 구현 |
| IAM-003 | 프로젝트 단위 접근권한·격리 | P0 | `api/common.py` require_project/load_owned | test_project_isolation | 구현 |
| IAM-004 | 사용자 초대·비활성화 | P1 | `api/admin.py` 등록(임시 비밀번호)·비활성화·세션 무효화 | test_disabled_user_session_revoked | 부분 — 초대 메일 발송 없음(임시 비밀번호 전달 방식) |
| IAM-005 | 비밀번호 정책·잠금 | P1 | `security/passwords.py`, 5회 실패 15분 잠금, 첫 로그인 변경 강제 | test_login_failure_lockout, test_weak_password_rejected | 구현 |
| IAM-006 | SSO/LDAP/AD | P2 | `users.sso_subject` 컬럼만 예약 | - | 미구현 |
| IAM-007 | 로그인·권한 변경 감사로그 | P0 | `services/audit.py` 해시 체인 | test_audit_chain_detects_tampering | 구현 |

## 4.2 ~ 4.10 핵심 기능

| 절 | 요구사항 | 구현 | 검증 | 상태 |
|---|---|---|---|---|
| 4.2 | 프로젝트 생성·수정·종료, 코드/고객사/유형/기간/상태 | `api/projects.py` | UI E2E, test_flows | 구현 |
| 4.2 | 환경(개발/검증/스테이징/운영) | environments | test_runner_playwright(BASE_URL 전달) | 구현 |
| 4.2 | 프로젝트별 도구 연결·품질 정책·게이트·멤버 | integrations / policies / members | test_flows | 구현 |
| 4.2 | 산출물·증적 보관 정책 | `projects.evidence_retention_days` → `evidence.retention_until` | test_evidence… | 부분 — 보존기간 기록·표시, 만료 자동 파기 작업은 미구현 |
| 4.3 | 품질 계획서 등록·버전 관리 | 정책 버전 관리 + 증적 업로드(PROJECT) | test_policy_versioning_and_na | 부분 — 계획서 전용 문서 화면 없음(증적으로 관리) |
| 4.3 | 지표·산식·목표/경고/차단 | `services/catalog.py`, quality_metrics | test_policy_versioning_and_na | 구현 |
| 4.3 | 요구사항-테스트-결함-조치-증적 추적 | `/projects/{id}/traceability` | test_manual_tests_traceability… | 구현 |
| 4.3 | 기준 변경 승인·이력 | 정책 DRAFT→승인→ACTIVE/RETIRED, 변경 사유 | test_policy_versioning_and_na | 구현 |
| 4.3 | 프로젝트 템플릿 | 정책 템플릿 GENERAL_SI / AX_RAG | test_flows | 부분 — 정책 템플릿만(스위트·체크리스트 템플릿은 후속) |
| 4.4 | 계획/스위트/케이스, 파일 가져오기, 버전 | `api/tests.py` CSV/XLSX | test_manual_tests… | 구현 |
| 4.4 | 결과 상태 PASS/FAIL/BLOCKED/SKIPPED/NOT_RUN/ERROR, 자동/수동 구분 | test_results, run_type | test_flows | 구현 |
| 4.4 | 요구사항 커버리지 | REQ_COVERAGE 지표 | test_manual_tests… | 구현 |
| 4.5 | 도구 연결 설정·상태·연결 테스트·비활성화·버전/라이선스 메모 | `api/integrations.py`, `services/integrations.py` | test_not_configured…, test_sonarqube… | 구현 |
| 4.5 | 인증정보 평문 저장 금지 | `security/crypto.py`(Fernet), 화면 재노출 없음 | test_secrets_never_exposed | 구현 — Vault/KMS 연계는 후속 |
| 4.6 | Job 생성·큐·격리 러너·수집·재계산·재시도 | `services/jobs.py`, `services/runner.py` | test_not_configured_and_job_controls, test_real_playwright_run | 구현 |
| 4.6 | idempotency·timeout·취소·동시 제한·correlation ID | 동일 | test_not_configured_and_job_controls, test_runner_timeout… | 구현 |
| 4.7 | 필수 위젯 14종 | `views/dashboard.js` | UI E2E | 구현 — 위젯은 연계 도구 결과가 있을 때 표시, 없으면 N/A |
| 4.7 | 필터: 프로젝트·기간·환경 | dashboard API | UI E2E | 구현 |
| 4.7 | 필터: 시스템·테스트 유형·도구·빌드/커밋·중요도 | - | - | 부분 — 각 상세 화면(실행·측정 이력)에서 확인, 대시보드 필터는 후속 |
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
| 5.3.1 | 분모 0 → N/A, Judge 모델·버전 기록, 표본 수, 기준 변경 시 비교 불가 표시 | scoring, ai_evaluations.judge_model, compare.note | 부분 — 표본 수 표시, 신뢰구간 계산은 후속 |
| 5.4 | RAG 평가(Precision@K, Recall@K, MRR/NDCG …) | DeepEval/Promptfoo/표준 JSON 메트릭 수집 | 부분 — 순위 지표는 도구 결과를 표준 JSON 으로 가져오는 방식(자체 계산 없음) |
| 5.5 | Agent 평가(목표 달성·도구 정확도·무단 작업 등) | AGENT_TASK_SUCCESS, TOOL_CALL_ACCURACY, AGENT_UNAUTHORIZED_ACTIONS | 부분 — Trace 기반 단계별 자동 분석은 후속 |
| 5.6 | AI 보안 테스트(Prompt Injection·PII·권한 우회 …) | Promptfoo 레드팀 결과 수집, PII_LEAKAGE·무단 작업 지표 | 부분 — 공격 생성은 Promptfoo 에 위임 |

## 6. 일반 SI 품질 — 각 전문 도구 결과로 측정

| 절 | 측정 | 도구 | 상태 |
|---|---|---|---|
| 6.1/6.2 | 기능·화면·API | Playwright, JUnit(범용), Tosca(JUnit) | 구현 |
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
| 11.1 | AI 지원 10종 | 부분 — 테스트 케이스 초안, 실패 로그 요약, 유사 결함, 원인 후보, 보고서 초안 구현. 테스트 데이터 후보·지표 변화 원인 설명·위험 추천은 후속 |
| 11.2/11.3 | 권한·데이터 등급 확인→마스킹→승인된 게이트웨이→근거 연결→사람 검토 | 구현 (외부 LLM 이중 승인, 전송 전 마스킹, 제안/승인 분리) |
| 11.4 | 모델 추상화(Provider·timeout·prompt version·data policy) | 부분 — Ollama/OpenAI 호환, 토큰·비용 추적·rate limit·fallback 은 후속 |
| 12.1 | TLS·암호화·RBAC·입력검증·CSRF/XSS/SQLi 방어·감사 위변조 방지 | 구현 — TLS 는 리버스 프록시에서 종료(운영 가이드) |
| 12.1 | 관리자 MFA, API rate limiting, SBOM | 미구현 — 로그인 잠금만 제공 |
| 12.3 | Health/Readiness, 백업/복구, 마이그레이션, 작업 큐 모니터링 | 구현 (`/healthz`, `/readyz`, `axqa backup/restore`, 시스템 상태 화면) |
| 13 | 플랫폼 내 알림, 중복 방지 | 구현 |
| 13 | 이메일·Webhook 채널, 사용자별 구독 설정 | 미구현 |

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

> 미검증 항목: 실제 SonarQube·ZAP·Phoenix·LangSmith 서버, promptfoo/k6/deepeval/GX CLI 실행은 이 저장소 CI 에 해당 도구가 설치되어 있지 않아
> **공식 결과 형식 샘플과 모의 API 서버로 검증**했습니다. 도입 시 [연계 문서](../integrations/integration-contract.md)의 'POC 확인 절차'를 수행하세요.
