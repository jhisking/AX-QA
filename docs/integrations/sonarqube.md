# SonarQube 연계
- 어댑터: `axqa/integrations/sonarqube.py` · 기능: 연결 테스트, API 수집, Webhook
- API: `/api/server/version`, `/api/authentication/validate`, `/api/qualitygates/project_status`, `/api/measures/component`, `/api/project_analyses/search`
- 인증: 사용자 토큰을 Basic 인증 사용자명으로 전달(구·신 버전 공통)
- 측정값: Quality Gate(OK=1), bugs, vulnerabilities, coverage, duplicated_lines_density. 분석 revision 을 커밋으로 기록
- SonarQube Quality Gate 는 플랫폼 게이트의 **입력값(CODE_QUALITY_GATE)** 이며 플랫폼 게이트와 별개(명세 2.2.7)
- Webhook: SonarQube 프로젝트 설정 > Webhooks 에 `http(s)://<AX-QA>/api/v1/webhooks/sonarqube/<연계ID>` 와 Secret 을 등록하고, 연계 설정의 `webhook_secret` 에 같은 값 입력 → 분석 완료 시 자동 수집(HMAC-SHA256 검증, 같은 taskId 중복 방지)
- 검증: 모의 SonarQube API 서버로 자동 테스트. 실제 서버(10.x)에서 POC 필요
