# Tricentis Tosca 연계
- 어댑터: `axqa/integrations/junit.py` (ToscaAdapter) · 기능: JUnit XML 결과 가져오기
- Tosca CI 실행 결과를 JUnit 형식으로 내보내 가져온다. 케이스 외부 키는 `classname::name`
- Tosca Server/REST API 직접 제어(실행 트리거·양방향 동기화)는 라이선스·제품 버전별 API 접근 범위 확인 후 확장(명세 2.2.1, 18장 MVP 제외)
- 대체 도구: Playwright 기반 웹 E2E
