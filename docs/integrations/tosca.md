# Tricentis Tosca 연계
- 어댑터: `axqa/integrations/junit.py` (ToscaAdapter) · 기능: JUnit XML 결과 가져오기
- Tosca CI 실행 결과를 JUnit 형식으로 내보내 가져온다. 케이스 외부 키는 `classname::name`
- Tosca Server/REST API 직접 제어(실행 트리거·양방향 동기화)는 라이선스·제품 버전별 API 접근 범위 확인 후 확장(명세 2.2.1, 18장 MVP 제외)
- 대체(무료·폐쇄망, v0.4): **자체 테스트 설계 기능** — 화면 모델·HTML 스캔(XScan 대체)·경계값/동등분할 테스트 데이터·위험 기반 우선순위·단위/통합 체크리스트·Playwright 초안 생성 → [테스트 설계](../design/test-design.md), [ADR-0007](../decisions/ADR-0007-builtin-test-design-and-tracing.md). 실행은 Playwright 연계
