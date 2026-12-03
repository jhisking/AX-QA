# AGENTS.md — 개발 에이전트·개발자 작업 규칙

이 저장소의 기준 명세는 [`docs/AX-QA-PLATFORM-SPEC.md`](docs/AX-QA-PLATFORM-SPEC.md) 입니다(Constitution). 아래 규칙은 명세 0장·17장을 저장소 구조에 맞게 구체화한 것입니다.

## 절대 규칙
1. 명세의 기능을 임의로 생략하거나 목업으로 대체하지 않는다. 구현하지 않은 기능은 화면에서 활성화하지 않고 [추적표](docs/requirements/traceability.md)에 `미구현`으로 남긴다.
2. 외부 도구 기능을 재개발하지 않는다. 공식 CLI·API·결과 파일 연계를 우선한다. 예외: 무료·폐쇄망 대안이 없는 유료 상용 도구(Tosca, LangSmith)의 핵심 기능은 [ADR-0007](docs/decisions/ADR-0007-builtin-test-design-and-tracing.md) 범위에서 자체 구현한다.
3. 연결되지 않은 도구, 실행되지 않은 테스트를 성공으로 표시하지 않는다(`NOT_CONFIGURED`, `NOT_RUN`, `N/A`, `HOLD`).
4. AI 결과는 `ai_suggestions`(PROPOSED)로만 저장한다. 결함 종료·심각도 확정·배포 승인을 AI 가 하지 않는다.
5. 점수는 산식·분자·분모·출처·시각·도구 버전·평가셋 버전과 함께 저장한다(`measurements`).
6. 외부 LLM 전송은 기본 차단, 전송 전 마스킹(`security/masking.py`).
7. 주요 작업은 `services/audit.log()` 로 감사 로그를 남긴다.
8. 비밀정보는 `security/crypto.py` 로만 저장하고 API 응답·로그에 평문을 넣지 않는다.
9. 설계 변경은 `docs/decisions/ADR-XXXX-*.md` 로 남긴다.

## 코드 구조 규칙
| 계층 | 책임 | 금지 |
|---|---|---|
| `axqa/api/*` | 입력 검증(`Body`), 권한 확인(`require_project`/`load_owned`), 응답 | SQL 업무 규칙 작성, 다른 프로젝트 데이터 조회 |
| `axqa/services/*` | 업무 규칙, DB 접근(`db.query/insert/update`) | Flask `request` 직접 사용 |
| `axqa/integrations/*` | 도구 결과 → `IngestResult` 변환, 실행 명령 구성 | DB 저장(→ `services/ingest.py`), 셸 문자열 명령 |
| `axqa/web/static/*` | 화면. 값은 `html``` 템플릿으로만 출력(XSS 방지) | 인라인 스크립트/스타일(CSP), 외부 CDN |

- 프로젝트 소속 리소스를 id 로 조회할 때는 반드시 `load_owned(table, id, 권한)` 를 쓴다(프로젝트 격리).
- 새 권한은 `security/rbac.py` 의 `PERMISSIONS`/`ROLE_PERMISSIONS` 에만 추가한다(시작 시 DB 동기화).
- 새 지표는 `services/catalog.py` 의 `METRICS` 에 산식과 함께 추가한다.
- DB 변경은 새 마이그레이션 파일(`axqa/migrations/000N_*.sql`)로만 한다. 기존 파일은 수정하지 않는다.
- API 를 추가·변경하면 `python tools/gen_docs.py` 로 OpenAPI·데이터 사전을 갱신한다.

## 작업 절차 (Definition of Done)
1. 관련 명세 절과 요구사항 ID 를 확인하고 추적표에 연결한다.
2. 구현 + 테스트(`tests/`) 작성. 외부 도구는 실제 결과 샘플을 `tests/fixtures/` 에 둔다.
3. `python -m pytest` 통과, 화면 변경 시 `tests/e2e/ui_smoke.py` 통과.
4. 테스트하지 못한 항목은 PR 설명과 추적표에 `미검증`으로 적는다.
5. 보안 민감 변경(인증, 권한, 러너, 비밀정보, LLM)은 별도 리뷰를 요청한다.
6. 변경 요약·테스트 결과·남은 위험을 보고한다.
