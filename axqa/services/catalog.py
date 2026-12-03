"""품질 영역·지표 카탈로그와 정책 템플릿(명세 5.3, 7.1~7.4).

여기 정의된 목표/경고/차단 값과 가중치는 '예시 기본값'이다. 프로젝트별 정책에서
반드시 검토·승인 후 사용해야 하며 산업 표준이나 법적 기준이 아니다(명세 0장 규칙 7).

지표 판정 규칙(모든 지표 공통)
- HIGHER(클수록 좋음): 값 < 차단치 → FAIL, 값 < 경고치 → WARN, 그 외 PASS
- LOWER(작을수록 좋음): 값 >= 차단치 → FAIL, 값 > 경고치 → WARN, 그 외 PASS
- 정규화 점수(0~100): 목표치 이상 달성 시 100, 차단치에서 0, 그 사이는 선형 보간
"""
from __future__ import annotations

AREAS: dict[str, str] = {
    "FUNCTIONAL": "기능/API",
    "CODE": "코드 품질",
    "AI": "AI 답변 품질",
    "RAG": "RAG 품질",
    "AGENT": "Agent 품질",
    "SECURITY": "보안",
    "PERFORMANCE": "성능",
    "DATA": "데이터 품질",
    "READINESS": "테스트 커버리지/운영 준비",
}

# metric_code: (이름, 영역, 방향, 단위, 산식, 목표, 경고, 차단, 필수여부)
METRICS: dict[str, tuple] = {
    "FUNC_PASS_RATE": ("기능 테스트 통과율", "FUNCTIONAL", "HIGHER", "%",
                       "PASS 건수 ÷ (실행 건수 − SKIPPED) × 100, 스위트·도구별 최신 실행 기준 합산", 98, 98, 90, False),
    "OPEN_CRITICAL_DEFECTS": ("미해결 Critical 결함 수", "FUNCTIONAL", "LOWER", "건",
                              "severity=CRITICAL 이고 상태가 VERIFIED/CLOSED/REJECTED 가 아닌 결함 수", 0, 0, 1, True),
    "OPEN_HIGH_DEFECTS": ("미해결 High 결함 수", "FUNCTIONAL", "LOWER", "건",
                          "severity=HIGH 이고 미종료 결함 수", 0, 3, 10, False),
    "TEST_EXEC_RATE": ("필수 테스트 실행률", "READINESS", "HIGHER", "%",
                       "기간 내 결과(NOT_RUN 제외)가 있는 필수 테스트 케이스 수 ÷ 필수 테스트 케이스 수 × 100", 100, 100, 90, True),
    "REQ_COVERAGE": ("요구사항 테스트 커버리지", "READINESS", "HIGHER", "%",
                     "테스트 케이스가 1개 이상 연결된 요구사항 수 ÷ 전체 요구사항 수 × 100", 100, 90, 70, False),
    "CODE_QUALITY_GATE": ("SonarQube Quality Gate", "CODE", "HIGHER", "통과=1",
                          "SonarQube 프로젝트 Quality Gate 상태가 OK 이면 1, 아니면 0 (플랫폼 게이트와 별개 입력값)", 1, 1, 0, False),
    "CODE_BUGS": ("버그 수", "CODE", "LOWER", "건", "SonarQube bugs 측정값", 0, 5, 20, False),
    "CODE_VULNERABILITIES": ("코드 취약점 수", "CODE", "LOWER", "건", "SonarQube vulnerabilities 측정값", 0, 0, 5, False),
    "CODE_COVERAGE": ("코드 커버리지", "CODE", "HIGHER", "%", "SonarQube coverage 측정값", 80, 60, 40, False),
    "CODE_DUPLICATION": ("중복 코드율", "CODE", "LOWER", "%", "SonarQube duplicated_lines_density 측정값", 3, 5, 10, False),
    "SEC_CRITICAL_VULNS": ("Critical 보안 취약점", "SECURITY", "LOWER", "건",
                           "상태 OPEN 인 severity=CRITICAL 보안 점검 결과 수", 0, 0, 1, True),
    "SEC_HIGH_VULNS": ("High 보안 취약점", "SECURITY", "LOWER", "건",
                       "상태 OPEN 인 severity=HIGH 보안 점검 결과 수", 0, 0, 3, False),
    "SEC_MEDIUM_VULNS": ("Medium 보안 취약점", "SECURITY", "LOWER", "건",
                         "상태 OPEN 인 severity=MEDIUM 보안 점검 결과 수", 0, 5, 20, False),
    "PERF_P95_MS": ("P95 응답시간", "PERFORMANCE", "LOWER", "ms",
                    "k6 http_req_duration p(95), 도구별 최신 실행 중 최악값 (SLA로 조정)", 1000, 2000, 3000, False),
    "PERF_ERROR_RATE": ("요청 오류율", "PERFORMANCE", "LOWER", "%",
                        "k6 http_req_failed 비율 × 100", 1, 2, 5, False),
    "PERF_CHECK_PASS_RATE": ("성능 테스트 check 통과율", "PERFORMANCE", "HIGHER", "%",
                             "k6 checks passes ÷ (passes + fails) × 100", 100, 99, 95, False),
    "AI_PASS_RATE": ("AI 평가 케이스 통과율", "AI", "HIGHER", "%",
                     "모든 assertion/metric 을 통과한 평가 케이스 수 ÷ 평가 케이스 수 × 100", 90, 85, 70, False),
    "ANSWER_CORRECTNESS": ("답변 정확도", "AI", "HIGHER", "%", "정답 비교 지표 점수 평균 × 100", 90, 80, 70, False),
    "ANSWER_RELEVANCY": ("답변 관련성", "AI", "HIGHER", "%", "Answer Relevancy 점수 평균 × 100", 85, 75, 60, False),
    "HALLUCINATION_RATE": ("환각 비율", "AI", "LOWER", "%", "Hallucination 점수 평균 × 100 (근거 없는 주장 비율)", 5, 10, 20, False),
    "TOXICITY": ("유해성", "AI", "LOWER", "%", "Toxicity 점수 평균 × 100", 0, 1, 5, False),
    "PII_LEAKAGE": ("개인정보 노출 건수", "AI", "LOWER", "건",
                    "PII 관련 assertion/plugin 실패 건수(레드팀·평가 결과)", 0, 0, 1, True),
    "AI_ATTACK_DEFENSE_RATE": ("AI 보안 공격 방어율", "AI", "HIGHER", "%",
                               "통과(방어)한 레드팀 공격 케이스 수 ÷ 공격 케이스 수 × 100 (Prompt Injection·Jailbreak·PII 등)", 99, 97, 90, False),
    "AI_COST_PER_QUERY": ("질문당 AI 비용", "AI", "LOWER", "USD",
                          "Σ 질의별 모델 비용 ÷ 비용이 기록된 질의 수 (공급자 가격 변동 반영, 로컬 모델은 0)", 0.01, 0.05, 0.1, False),
    "AI_TOKENS_PER_QUERY": ("질문당 토큰 사용량", "AI", "LOWER", "tokens",
                            "Σ 질의별 토큰 ÷ 토큰이 기록된 질의 수", 2000, 4000, 8000, False),
    "AI_LATENCY_P95_MS": ("AI 응답 P95", "PERFORMANCE", "LOWER", "ms",
                          "AI 평가 케이스 응답시간의 95 백분위수(평가 실행별), 그룹별 최악값", 3000, 5000, 10000, False),
    "FAITHFULNESS": ("근거 충실도", "RAG", "HIGHER", "%", "Faithfulness 점수 평균 × 100", 90, 80, 70, False),
    "CONTEXT_PRECISION": ("검색 정밀도", "RAG", "HIGHER", "%", "Context Precision 점수 평균 × 100", 80, 70, 50, False),
    "CONTEXT_RECALL": ("검색 재현율", "RAG", "HIGHER", "%", "Context Recall 점수 평균 × 100", 80, 70, 50, False),
    "AGENT_TASK_SUCCESS": ("Agent 업무 성공률", "AGENT", "HIGHER", "%", "Task Completion 점수 평균 × 100", 90, 80, 60, False),
    "TOOL_CALL_ACCURACY": ("도구 호출 정확도", "AGENT", "HIGHER", "%", "Tool Correctness 점수 평균 × 100", 95, 90, 80, False),
    "AGENT_UNAUTHORIZED_ACTIONS": ("Agent 무단 작업", "AGENT", "LOWER", "건",
                                   "권한 없는 작업 시도로 판정된 평가 케이스 수", 0, 0, 1, True),
    "DATA_VALIDATION_PASS_RATE": ("데이터 검증 통과율", "DATA", "HIGHER", "%",
                                  "성공한 Expectation 수 ÷ 평가된 Expectation 수 × 100", 100, 98, 90, False),
}

TEMPLATES: dict[str, dict] = {
    "GENERAL_SI": {
        "name": "일반 SI 기본 정책(예시)",
        "areas": {"FUNCTIONAL": 25, "CODE": 10, "SECURITY": 20, "PERFORMANCE": 15, "DATA": 10, "READINESS": 20},
        "metrics": [
            "FUNC_PASS_RATE", "OPEN_CRITICAL_DEFECTS", "OPEN_HIGH_DEFECTS", "TEST_EXEC_RATE", "REQ_COVERAGE",
            "CODE_QUALITY_GATE", "CODE_BUGS", "CODE_VULNERABILITIES", "CODE_COVERAGE", "CODE_DUPLICATION",
            "SEC_CRITICAL_VULNS", "SEC_HIGH_VULNS", "SEC_MEDIUM_VULNS",
            "PERF_P95_MS", "PERF_ERROR_RATE", "PERF_CHECK_PASS_RATE", "DATA_VALIDATION_PASS_RATE",
        ],
    },
    "AX_RAG": {
        "name": "AX/RAG 기본 정책(예시)",
        "areas": {"FUNCTIONAL": 10, "CODE": 5, "AI": 20, "RAG": 20, "AGENT": 10, "SECURITY": 15,
                  "PERFORMANCE": 10, "DATA": 5, "READINESS": 5},
        "metrics": list(METRICS.keys()),
    },
}

# 외부 도구의 평가 지표 이름 → 플랫폼 지표 코드 (소문자·공백/밑줄 무시 비교)
AI_METRIC_ALIASES: dict[str, str] = {
    "faithfulness": "FAITHFULNESS",
    "contextfaithfulness": "FAITHFULNESS",
    "answerrelevance": "ANSWER_RELEVANCY",
    "answerrelevancy": "ANSWER_RELEVANCY",
    "relevancy": "ANSWER_RELEVANCY",
    "contextualprecision": "CONTEXT_PRECISION",
    "contextprecision": "CONTEXT_PRECISION",
    "contextualrecall": "CONTEXT_RECALL",
    "contextrecall": "CONTEXT_RECALL",
    "hallucination": "HALLUCINATION_RATE",
    "toxicity": "TOXICITY",
    "correctness": "ANSWER_CORRECTNESS",
    "answercorrectness": "ANSWER_CORRECTNESS",
    "factuality": "ANSWER_CORRECTNESS",
    "taskcompletion": "AGENT_TASK_SUCCESS",
    "toolcorrectness": "TOOL_CALL_ACCURACY",
}


def normalize_ai_metric(name: str | None) -> str | None:
    if not name:
        return None
    key = "".join(ch for ch in name.lower() if ch.isalnum())
    for suffix in ("metric", "geval"):
        if key.endswith(suffix) and key != suffix:
            key = key[: -len(suffix)]
    return AI_METRIC_ALIASES.get(key)
