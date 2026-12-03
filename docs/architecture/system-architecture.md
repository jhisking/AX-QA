# 시스템 아키텍처

```
[사용자 브라우저] ── HTTPS(프록시) ──▶ [AX-QA 웹/API 서버 (Flask + waitress)]
                                            │  api/ (RBAC·CSRF·입력검증·감사)
                                            │  services/ (정책·점수·작업·수집·보고서·Copilot)
                                            │  integrations/ (도구 어댑터 12종)
                                            ├──▶ SQLite(WAL)  axqa.db
                                            ├──▶ 객체 저장소  data/objects (증적·원본 결과·보고서)
                                            ├──▶ 작업 큐(jobs 테이블) ──▶ 워커(내장 스레드 또는 별도 프로세스)
                                            │                               └─▶ 격리 러너 ─▶ Playwright / k6 / Promptfoo / ZAP / DeepEval / GX CLI
                                            ├──▶ 외부 도구 API: SonarQube, ZAP, Phoenix, LangSmith (HTTP)
                                            └──▶ LLM Gateway ─▶ Ollama / vLLM / OpenAI 호환 (마스킹 후)
```

명세 3.1 논리 아키텍처와의 대응
| 명세 구성 요소 | 구현 |
|---|---|
| Web Frontend | `axqa/web/static` (ES 모듈 SPA) |
| API Gateway | Flask before/after_request (인증·CSRF·상관 ID·보안 헤더) |
| Identity & RBAC | `security/rbac.py`, `services/users.py` |
| Project & Quality Mgmt | `api/projects.py`, `services/policies.py`, `services/scoring.py` |
| Test / AI Evaluation / Defect / Dashboard / Evidence / Integration Mgmt | `api/*.py` 각 Blueprint |
| Orchestration + Job Queue/Scheduler/Worker | `services/jobs.py` (ADR-0003) |
| Tool Adapters | `integrations/*.py` |
| Relational DB / Object Storage / Audit Store / Metrics Store | SQLite 테이블 / LocalObjectStorage / audit_logs(해시 체인) / measurements |
| AI Analysis Layer / LLM Gateway | `services/copilot.py`, `services/llm.py` |

요청 흐름 예(Playwright 실행): 화면 '실행' → `POST /integrations/{id}/run` → 권한·설정 검증 → jobs(QUEUED) → 워커 claim(RUNNING)
→ runner(argv, 허용 경로, 시간 제한) → 결과 파일 → 원본 증적 저장(SHA-256) → COLLECTING → adapter.parse → ingest(test_runs·results·measurements)
→ 점수 재계산·스냅샷 → 알림 → SUCCEEDED.
