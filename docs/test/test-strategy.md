# 테스트 전략

| 레벨 | 위치 | 내용 |
|---|---|---|
| 단위 | tests/test_parsers.py | 도구별 실제 결과 형식 샘플 → 공통 모델 변환, 마스킹 |
| API·권한·보안 | tests/test_auth_rbac.py | 로그인·잠금·CSRF·역할 권한·프로젝트 격리·세션 무효화·감사 위변조 탐지·보안 헤더 |
| 통합(업무 흐름) | tests/test_flows.py | 수집→측정→점수/게이트→결함→보고서, 작업 제어(NOT_CONFIGURED·idempotency·취소·재시도), 비밀정보 비노출, SonarQube 모의 API·Webhook, 정책 버전·N/A, 증적 변조 탐지, AI 데이터셋·비교, Copilot(모의 Ollama)·마스킹·사람 승인, 백업/복구 |
| 러너·실제 도구 | tests/test_runner_playwright.py | 러너 허용 목록·시간 제한·환경 격리·마스킹, **실제 Chromium 으로 Playwright 테스트 실행** 후 수집 |
| E2E(화면) | tests/e2e/ui_smoke.py | 실제 서버+브라우저: 로그인·비밀번호 변경·프로젝트/환경/도구/결과 가져오기/결함/보고서, 전체 메뉴 순회, 콘솔 오류 0 |
| 배포 | .github/workflows | Linux(3.10/3.12/3.13)·Windows·Docker 헬스체크, 릴리스 시 오프라인 패키지 설치 검증 |

실행: `python -m pytest` (Playwright 미설치 환경에서는 실제 브라우저 테스트만 skip)
