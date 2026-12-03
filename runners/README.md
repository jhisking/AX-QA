# 러너(Runner) 예제

AX-QA 는 외부 도구를 다시 만들지 않고 **러너 서버에 설치된 도구 CLI 를 실행**해 결과 파일을 수집합니다.
각 폴더는 도구 연계 설정의 `workspace`(작업 폴더)로 바로 쓸 수 있는 최소 예제입니다.

| 폴더 | 도구 | 연계 설정 예 | 결과 |
|---|---|---|---|
| `playwright/` | Playwright | workspace=이 폴더, executable=`npx` | JUnit XML |
| `promptfoo/` | Promptfoo | workspace=이 폴더, config_file=`promptfooconfig.yaml` | JSON |
| `k6/` | Grafana k6 | workspace=이 폴더, script=`script.js` | summary JSON |
| `deepeval/` | DeepEval | workspace=이 폴더, test_file=`test_rag.py` | TestRun JSON |
| `great-expectations/` | Great Expectations | workspace=이 폴더, script=`run_checkpoint.py` | Validation JSON |

## 설치 위치와 보안
- 작업 폴더는 서버 설정 `AXQA_RUNNER_ALLOWED_ROOTS` 안에 있어야 합니다(기본: `<데이터폴더>/workspace`).
- 실행 파일 이름은 `AXQA_RUNNER_ALLOWED_EXECUTABLES` 허용 목록에 있어야 합니다.
- 러너는 셸 없이 실행하며, 서버 환경변수는 전달하지 않습니다. 대상 URL 은 환경(Environment)의 `base_url` 이 `BASE_URL` 로 전달됩니다.
- 폐쇄망: 인터넷 PC 에서 `npm pack`/`pip download` 로 도구 패키지를 받아 반입합니다(docs/operations/runner-setup.md).
