# 러너(테스트 도구) 구성

AX-QA 워커는 서버에 설치된 도구 CLI 를 실행한다. 도구는 **사용하는 것만** 설치한다.

| 도구 | 설치(인터넷 PC 에서 반입) | 연결 테스트 명령 |
|---|---|---|
| Playwright | Node.js 18+ 설치 → 테스트 프로젝트에서 `npm ci`, 브라우저는 `npx playwright install chromium` 후 `PLAYWRIGHT_BROWSERS_PATH` 폴더 반입 | `npx playwright --version` |
| Promptfoo | `npm pack promptfoo` 후 반입해 `npm i -g promptfoo-*.tgz` (또는 프로젝트 로컬) | `promptfoo --version` |
| k6 | 공식 배포 바이너리(k6 / k6.exe) 반입, PATH 등록 | `k6 version` |
| DeepEval | `pip download deepeval -d wheels` → `pip install --no-index --find-links wheels deepeval` | `deepeval --version` |
| Great Expectations | `pip download great_expectations` 후 동일 | python -c "import great_expectations" |
| OWASP ZAP | 공식 Cross Platform 패키지 + Java 17 반입 | `zap.sh -cmd -version` |
| SonarQube / Phoenix | 각자 서버로 설치 → AX-QA 는 API 로 연결 | 연결 테스트 버튼 |

## 작업 폴더
1. `AXQA_RUNNER_ALLOWED_ROOTS`(기본 `<데이터>/workspace`) 아래에 테스트 프로젝트를 둔다. 예: `/var/lib/axqa/workspace/shop-e2e`
2. 도구 연계 설정의 `workspace` 에 그 경로를 입력하고 연결 테스트 → 실행.
3. 예제: 저장소의 `runners/examples/*`

## 별도 러너 서버
부하·보안 테스트를 분리하려면 같은 AX-QA 패키지를 러너 서버에 설치하고 DB·데이터 폴더를 공유 스토리지(NFS)로 연결한 뒤
`python -m axqa worker` 만 실행한다(웹 서버는 `AXQA_EMBEDDED_WORKER=false`).
