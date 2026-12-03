# 인수 기준 점검 (명세 15.3)

| 인수 기준 | 근거 |
|---|---|
| P0 요구사항 100% 구현 또는 승인된 제외 목록 | [추적표](../requirements/traceability.md) — P0 전부 구현 |
| 모든 주요 화면이 실제 API 와 연결 | UI E2E(전체 메뉴 순회), 하드코딩 데이터 없음 |
| 가짜 성공 데이터 미사용 | 미설정 NOT_CONFIGURED, 미측정 N/A/HOLD (test_not_configured…, test_policy…) |
| 프로젝트 간 데이터 접근 차단 | test_project_isolation |
| 도구 실행 실패와 미설정 구분 | FAILED vs NOT_CONFIGURED (test_not_configured_and_job_controls) |
| 원본 결과와 표준 결과 추적 | raw_result_ref·evidence(is_raw)·measurements.source_id |
| 점수 산식 재계산 가능 | 스냅샷에 지표별 값·분자/분모·출처·정책 버전 저장 (ADR-0005) |
| 감사 로그 생성 | test_audit_chain_detects_tampering |
| 비밀정보 평문 저장·로그 노출 없음 | test_secrets_never_exposed, test_runner_timeout_env_isolation_and_masking |
| Job 중복 실행 방지·실패 복구 | idempotency, 재시도, stale 작업 복구 |
| 설치·배포·백업·복구 문서화 | docs/operations/* , test_backup_restore_cli |
