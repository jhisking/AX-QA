# DeepEval 연계
- 어댑터: `axqa/integrations/deepeval.py` · 기능: 연결 테스트(`deepeval --version`), 실행, JSON 가져오기
- 실행: `deepeval test run <test_file>` + `DEEPEVAL_RESULTS_FOLDER=<output>`(결과 JSON 저장), `DEEPEVAL_TELEMETRY_OPT_OUT=YES`
- 결과: TestRun JSON `testCases[].metricsData[]` (camelCase/snake_case 모두 허용)
- 매핑: Faithfulness, Answer Relevancy, Contextual Precision/Recall, Hallucination, Toxicity, Task Completion, Tool Correctness
- Judge 모델(`evaluationModel`)을 평가 기록에 저장 — LLM-as-a-Judge 결과는 사람 검토 전 참고값
- 주의: DeepEval 버전에 따라 결과 파일 이름·필드가 달라질 수 있어 도입 시 POC 로 확인
