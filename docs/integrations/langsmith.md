# LangSmith 연계(선택)
- 어댑터: `axqa/integrations/observability.py` (LangSmithAdapter) · 기능: 연결 테스트(`x-api-key`, `/api/v1/sessions`), 표준 AI 평가 JSON 가져오기, Trace 링크
- 라이선스: SaaS 상용(무료 플랜 존재), Self-hosted 는 Enterprise — 폐쇄망 무료 운영 불가.
- 대체(무료·폐쇄망, v0.4): **내장 LLM 트레이스** — `tools/axqa_trace.py` SDK(@traceable 방식)·REST 수집, 실행 트리, 사람 피드백, 트레이스 → 평가 데이터셋, 기간 요약 → 품질 지표, 마스킹·보존기간([ADR-0007](../decisions/ADR-0007-builtin-test-design-and-tracing.md)). 대규모 관측은 Phoenix 연계
- Phoenix 와 동시 도입 시 데이터 중복·비용·운영 책임을 비교해 프로젝트별 주 관측 도구를 지정(명세 2.2.4)
