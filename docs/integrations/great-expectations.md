# Great Expectations 연계
- 어댑터: `axqa/integrations/great_expectations.py` · 기능: 연결 테스트(버전 출력), 스크립트 실행, JSON 가져오기
- 실행: 작업 폴더의 검증 스크립트를 `python <script>` 로 실행, 스크립트가 `AXQA_RESULT_FILE` 에 결과 JSON 저장(runners/examples/great-expectations)
- 형식: ExpectationSuiteValidationResult 또는 CheckpointResult(`run_results`)
- 측정값: DATA_VALIDATION_PASS_RATE = 성공/평가 Expectation, 실패 Expectation·컬럼·unexpected_count 요약
- 원본 데이터는 수집하지 않고 결과·메타데이터만 저장(명세 2.2.10)
