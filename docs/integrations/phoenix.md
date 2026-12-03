# Arize Phoenix 연계
- 어댑터: `axqa/integrations/observability.py` (PhoenixAdapter) · 기능: 연결 테스트(REST `/v1/projects` 인증까지 확인), **span 수집**(`/v1/projects/{project}/spans`, cursor 페이지, `collect_hours`) → AI 오류율·P95 지연·질문당 토큰, 표준 AI 평가 JSON 가져오기, Trace 링크
- Trace 링크 템플릿 예: `{endpoint}/projects/{project}/traces/{trace_id}`
- 평가 결과는 Phoenix evals 결과를 `axqa-ai-eval/v1` 표준 JSON 으로 내보내 가져온다(형식은 observability.py 상단 주석)
- Trace 자동 수집(REST/OTel)은 Phoenix 버전별 API 를 공식 문서로 확인한 뒤 추가할 예정(추적표 5.5)
- Prompt/Response 원문은 저장 전 마스킹. 프로젝트 정책상 저장 금지면 표준 JSON 에서 input/output 을 비워 가져온다


## 인증(2026-11 이후 Docker 이미지)
Phoenix Docker 이미지는 2026-11 릴리스부터 **인증이 기본 활성화**됩니다. `/healthz` 는 인증 없이 200 이므로
AX-QA 연결 테스트는 실제 수집에 쓰는 REST API 까지 호출해 확인합니다. 연결 등록 시 **API 키**(또는 `PHOENIX_ADMIN_SECRET`)를
비밀값에 넣고, 애플리케이션의 OTLP exporter 에도 `authorization: Bearer <키>` 헤더를 설정하세요.
실제 검증: `.github/workflows/integration-real.yml`(PHOENIX_ENABLE_AUTH=true, OTLP span 8건 → 수집 → 오류율 12.5%).
