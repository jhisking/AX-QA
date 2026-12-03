# 변경 이력

## 0.1.0 (2026-12-03) — 첫 릴리스(MVP)
- 인증·RBAC(9개 역할)·프로젝트 격리·감사 로그(해시 체인)
- 프로젝트·환경·참여자, 품질 정책 버전·승인, 점수·게이트(N/A/HOLD)
- 요구사항·추적표, 테스트 스위트·케이스·수동 실행
- 도구 연계 12종: Playwright, Promptfoo, SonarQube, k6, OWASP ZAP, DeepEval, Great Expectations, Arize Phoenix, LangSmith, Tosca, JUnit(범용), 표준 AI JSON
- 작업 큐·격리 러너(취소·재시도·시간 제한·idempotency), SonarQube Webhook
- AI 평가 데이터셋·평가 결과·비교, AI Copilot(로컬 LLM, 마스킹, 사람 승인)
- 결함 관리, 증적(SHA-256·민감정보 감지), 보고서 11종 × PDF/XLSX/CSV/JSON
- 폐쇄망 오프라인 설치 패키지(Linux/Windows), Docker 이미지, 백업/복구 CLI
