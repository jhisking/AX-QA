# Playwright 연계
- 어댑터: `axqa/integrations/playwright.py` · 기능: 연결 테스트, 실행, 가져오기(JUnit XML / JSON 리포터)
- 실행 명령: `npx playwright test --reporter=junit [--project=..] [--grep=..] [--workers=n] [경로]`, 결과 경로는 `PLAYWRIGHT_JUNIT_OUTPUT_NAME`
- 대상 URL: 환경의 base_url → `BASE_URL`, `PLAYWRIGHT_BASE_URL`
- 케이스 연결: JUnit `classname::name` 을 외부 키로 사용. 기존 케이스의 external_key 에 같은 값을 넣으면 결과가 그 케이스로 집계됨
- 검증: 실제 Chromium 실행 테스트(`tests/test_runner_playwright.py`), Playwright 1.63 에서 확인
- 폐쇄망: `npm pack @playwright/test` 와 `PLAYWRIGHT_BROWSERS_PATH` 브라우저 폴더를 반입(runner-setup.md)
