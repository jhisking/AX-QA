# 도구 연계 계약(Integration Contract)

모든 어댑터는 `axqa/integrations/base.py` 의 `ToolAdapter` 를 구현하고 결과를 `IngestResult` 하나로 돌려준다.

| 기능(capability) | 메서드 | 설명 |
|---|---|---|
| `connection_test` | `test_connection()` 또는 `version_command()` | API 도구는 HTTP 확인, CLI 도구는 러너에서 `--version` 실행 |
| `run` | `build_run()` → `RunSpec(argv, cwd, env, result_files)` | 러너가 셸 없이 실행. 결과 파일은 작업 출력 폴더에 생성되어야 함 |
| `collect` | `collect()` → `(IngestResult, 원본 bytes)` | API 수집. 원본 응답은 증적으로 보존 |
| `import` | `parse(files)` | 사용자가 올린 결과 파일 파싱 |

## IngestResult 종류
| kind | 저장 위치 | 표준 측정값 |
|---|---|---|
| TEST | test_runs / test_results (케이스 자동 연결) | FUNC_PASS_RATE (기능류 스위트) |
| AI | ai_evaluations / ai_evaluation_results | AI_PASS_RATE, 매핑된 메트릭 평균, PII_LEAKAGE, AGENT_UNAUTHORIZED_ACTIONS |
| SCAN | findings (fingerprint 중복 제거, 재점검 시 자동 해결) | SEC_SCAN_COMPLETED (+ 플랫폼 계산 SEC_*) |
| METRICS | measurements | 어댑터가 지정 |

## 상태 표시 원칙
- 필수 설정 누락: 연결 `NOT_CONFIGURED`, 작업 `NOT_CONFIGURED` (성공으로 표시하지 않음)
- 가져오기 전용 도구: `IMPORT_ONLY`
- 도구가 결과를 못 만든 경우: 작업 `FAILED` + 실행 로그 증적

## POC 확인 절차(도입 시 도구별 1회)
1. 공식 문서에서 사용 버전·라이선스·결과 형식을 확인하고 해당 도구 문서(이 폴더)에 기록한다.
2. 실제 도구로 결과 파일을 1개 만들어 **가져오기** 로 수집해 본다. 오류가 나면 파일을 `tests/fixtures/` 에 추가하고 어댑터를 보완한다.
3. 러너 서버에 CLI 를 설치하고 **연결 테스트 → 실행** 을 확인한다.
4. 결과 화면(테스트 실행/AI 평가/보안/측정 이력)과 대시보드 지표가 원본과 일치하는지 대조한다.
