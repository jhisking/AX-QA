# 참고 자료 요약 — AX 전환사업 QA 솔루션 TOP 3

원문: 「AX 전환사업의 선두주자 QA가 갖춰야 할 솔루션 TOP 3」(PDF, 5쪽). 아래는 개발에 반영한 요점입니다.

## QA 역량 4가지
1. 자동 품질검증(소스코드·API·화면·업무 프로세스) 2. AI 품질검증(정확도·환각·편향·일관성)
3. RAG 품질검증(검색 정확도·근거 일치율·출처 정확도) 4. 운영 품질관리(응답속도·비용·장애율·보안·개인정보 노출)

## 솔루션 구성
- TOP 3: Tricentis Tosca(엔터프라이즈 QA), Arize Phoenix(AI 품질 측정·추적), Promptfoo(AI 보안·검증)
- 추가: LangSmith, Playwright, Grafana k6, SonarQube, DeepEval, OWASP ZAP, Great Expectations
- 도입 우선순위: Promptfoo → Phoenix → Playwright → SonarQube → k6 → Great Expectations → Tosca(상용 검토)

## 통합 구조
통합 대시보드(품질점수·결함률·AI 정확도·보안·성능·테스트 진척률) ← 일반 QA(Tosca/Playwright), AI 품질(Phoenix/LangSmith),
AI 보안(Promptfoo/ZAP), 성능·데이터(k6/GE) ← 자동화 실행·결과 수집(Jenkins/GitLab CI/Python/API) → 품질 판정·조치(경고·결함 등록·재검증·배포 승인 통제)

## 측정 지표 → 플랫폼 지표 코드
| 자료의 지표 | 플랫폼 지표 |
|---|---|
| 정답 일치율 | ANSWER_CORRECTNESS |
| Hallucination 비율 | HALLUCINATION_RATE |
| Context Precision / Faithfulness | CONTEXT_PRECISION / FAITHFULNESS |
| Prompt Injection 공격 성공률(= 100 − 방어율) | AI_ATTACK_DEFENSE_RATE |
| 개인정보 유출 | PII_LEAKAGE |
| Agent 업무 성공률 | AGENT_TASK_SUCCESS |
| P95/P99 응답시간 | PERF_P95_MS(k6), AI_LATENCY_P95_MS(AI) |
| 질문당 AI 비용(Token) | AI_COST_PER_QUERY, AI_TOKENS_PER_QUERY |
| 회귀 테스트 통과율 | FUNC_PASS_RATE |

자료의 대시보드 수치(94.2% 등)는 원문에서도 구현 예시이며, 합격 기준은 서비스 위험도·업무 중요도에 따라 프로젝트 정책으로 정합니다.

## 로드맵 대응
1단계 AI 품질 측정(Promptfoo+Phoenix) · 2단계 자동화(Playwright+k6+SonarQube) · 3단계 통합 대시보드 · 4단계 AI QA 자동화(Copilot) · 5단계 표준화(정책 템플릿) — v0.1.0 에서 1~4단계 기반을 구현했고, 5단계는 정책 템플릿으로 시작했습니다.
