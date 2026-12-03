# 변경 이력

## 0.2.0 (2026-12-04) — 참고 자료(AX 전환 QA 솔루션 TOP 3) 반영
- AX 핵심 지표 대시보드: AI 답변 정확도·근거 충실도·업무 성공률·P95 응답시간·AI 보안 공격 방어율·질문당 비용
- 신규 지표: AI_ATTACK_DEFENSE_RATE, AI_COST_PER_QUERY, AI_TOKENS_PER_QUERY, AI_LATENCY_P95_MS (Promptfoo·표준 JSON 수집)
- 테스트 진척률·결함률 KPI
- CI/CD 연계: 프로젝트 API 토큰, tools/axqa_ci.py(결과 업로드·실행·작업 대기·배포 전 품질 게이트), Jenkinsfile·GitLab CI 예시
- 문서: 개발환경 스펙, CI/CD 연계, 참고 자료 요약


## 0.1.0 (2026-12-03) — 첫 릴리스(MVP)
- 인증·RBAC(9개 역할)·프로젝트 격리·감사 로그(해시 체인)
- 프로젝트·환경·참여자, 품질 정책 버전·승인, 점수·게이트(N/A/HOLD)
- 요구사항·추적표, 테스트 스위트·케이스·수동 실행
- 도구 연계 12종: Playwright, Promptfoo, SonarQube, k6, OWASP ZAP, DeepEval, Great Expectations, Arize Phoenix, LangSmith, Tosca, JUnit(범용), 표준 AI JSON
- 작업 큐·격리 러너(취소·재시도·시간 제한·idempotency), SonarQube Webhook
- AI 평가 데이터셋·평가 결과·비교, AI Copilot(로컬 LLM, 마스킹, 사람 승인)
- 결함 관리, 증적(SHA-256·민감정보 감지), 보고서 11종 × PDF/XLSX/CSV/JSON
- 폐쇄망 오프라인 설치 패키지(Linux/Windows), Docker 이미지, 백업/복구 CLI
