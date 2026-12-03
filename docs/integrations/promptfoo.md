# Promptfoo 연계
- 어댑터: `axqa/integrations/promptfoo.py` · 기능: 연결 테스트(`--version`), 실행, JSON 가져오기
- 실행 명령: `promptfoo eval -c <config> -o <output>/results.json --no-progress-bar --no-table` (공식 CLI 문서의 `-o/--output`, `--no-progress-bar`, `--no-table`)
- 결과 형식: `{evalId, results: {version, results[], stats}, metadata.promptfooVersion}` — `gradingResult.componentResults[]` 를 지표로 저장
- 지표 매핑: `context-faithfulness`→FAITHFULNESS, `answer-relevance`→ANSWER_RELEVANCY, `factuality`→ANSWER_CORRECTNESS, `context-recall`→CONTEXT_RECALL. LLM 채점형 assertion 은 LLM_JUDGE 로 구분
- 레드팀: `testCase.metadata.pluginId` 가 `pii*` → PII_LEAKAGE, `excessive-agency/rbac/bola/bfla` → AGENT_UNAUTHORIZED_ACTIONS
- 비밀값: 연계의 비밀값을 `secret_env` 에 지정한 환경변수로만 전달(로그 마스킹). 폐쇄망은 `ollama:` 공급자 사용
- 데이터셋: AI 데이터셋 화면의 'Promptfoo tests 내보내기' JSON 의 `tests` 를 설정 파일에서 사용
