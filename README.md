# AX-QA Platform

**SI·AX 통합 품질관리 플랫폼** — 기존 SI 품질관리와 생성형 AI·RAG·Agent(AX) 품질관리를 한곳에서 계획·실행·측정·추적합니다.
전문 도구(Playwright, Promptfoo, SonarQube, k6, OWASP ZAP, DeepEval, Great Expectations, Arize Phoenix, LangSmith, Tricentis Tosca)를
**다시 만들지 않고** CLI·API·결과 파일로 연계해, 결과를 공통 품질 데이터로 모으고 설명 가능한 점수·게이트·보고서를 만듭니다.

- 웹 브라우저로 접속하는 서버형 제품 (Windows/Linux, Docker)
- **모든 구성 요소가 무료·오픈소스** (Apache-2.0)
- **폐쇄망 설치·운영 가능**: 인터넷·CDN·외부 DB·메시지 브로커 없이 동작, 오프라인 설치 패키지 제공
- 기준 명세: [`docs/AX-QA-PLATFORM-SPEC.md`](docs/AX-QA-PLATFORM-SPEC.md) · 참고 자료: [`docs/reference/AX-QA-solutions-top3.md`](docs/reference/AX-QA-solutions-top3.md) · 요구사항 추적표: [`docs/requirements/traceability.md`](docs/requirements/traceability.md)
- 개발환경: [`docs/development/dev-environment.md`](docs/development/dev-environment.md) · 문서 사이트: https://jhisking.github.io/AX-QA/


> **설치 및 사용자 매뉴얼(v0.4.0)**: [Markdown](docs/manual/installation-user-manual.md) · [Word](docs/manual/AX-QA-installation-user-manual-v0.4.0.docx) · [PDF](docs/manual/AX-QA-installation-user-manual-v0.4.0.pdf)

## 주요 기능

| 영역 | 기능 |
|---|---|
| 인증·권한 | 로그인/로그아웃, 비밀번호 정책·잠금, **OTP 2단계 인증**(관리자 필수 정책), **LDAP/AD 로그인**, 초대 링크, 요청 제한, 9개 역할 RBAC, **프로젝트 간 데이터 격리**(서버 강제) |
| 프로젝트 | **템플릿**(SI 표준·AX RAG·AI Agent·데이터 이행)·기존 프로젝트 복제, 참여자·환경 관리, 증적 보존기간 **자동 파기·법적 보존**, Webhook 알림 |
| 품질 계획 | **품질 계획서 문서 버전·승인**, 정책 **버전 관리**(DRAFT→승인→ACTIVE), 영역 가중치, 지표별 목표/경고/차단·필수 여부, SI/AX 예시 템플릿 |
| 테스트 설계 | **화면 설계(UI 설계 지원·와이어프레임·HTML 스캔) → 단위테스트 체크리스트 자동 작성**, **업무 흐름도 그리기 → 통합테스트 체크리스트(시나리오) 자동 작성**, Playwright 테스트 초안, 결과 기록·결함 연결 (Tosca 대체) |
| 엑셀 산출물 | 단위/통합 체크리스트(표지·개정이력·요약 수식, 결과 엑셀 입력 후 가져오기), 화면정의서(가져오기 지원), 업무흐름 정의서, 흐름도 PNG |
| 테스트 관리 | 요구사항·추적표, 스위트·케이스(CSV/XLSX 가져오기), 수동 실행 결과 등록, 자동화 결과 자동 연결 |
| 도구 연계 | 12개 어댑터(10개 도구 + JUnit·표준 AI JSON 범용), 연결 테스트, 실행·API 수집·결과 파일 가져오기, SonarQube Webhook |
| 실행 오케스트레이션 | DB 기반 작업 큐·워커, 격리 러너(셸 미사용·허용 목록·시간 제한·취소·재시도·idempotency·상관 ID) |
| AX/AI 품질 | 평가 데이터셋 버전·승인·PII 경고, LLM/RAG/Agent 평가 결과, 모델·프롬프트·데이터셋 비교, 레드팀(PII·무단 작업) 지표, **RAG 순위 지표(P@K·R@K·MRR·nDCG)·출처/거절 정확도**, **Agent 도구 순서·과도 호출·HITL 준수**, Phoenix span 수집 |
| 품질 점검 | 코드(SonarQube)·성능(k6)·보안(ZAP, 재점검 자동 해결)·데이터(GE) 측정 이력 |
| AX 핵심 지표 | AI 답변 정확도·근거 충실도·업무 성공률·P95 응답시간·**AI 보안 공격 방어율·질문당 비용/토큰**, 테스트 진척률·결함률 |
| CI/CD 연계 | Jenkins·GitLab CI 용 프로젝트 토큰, `tools/axqa_ci.py`(결과 업로드·실행·**배포 전 품질 게이트 확인**) |
| 점수·게이트 | **도구·커밋·테스트 유형·심각도 필터**, **95% 신뢰구간·소표본 경고**, 산식·분자/분모·출처·도구 버전·평가셋 버전 보존, **N/A ≠ 0점**, 필수 지표 FAIL→FAIL / 미측정→HOLD |
| 결함 | 상태 흐름·승인 권한, 실패 테스트/취약점에서 결함 생성, 재검증 시 자동 재실행, 재발 기록 |
| 증적·감사 | SHA-256 무결성 검증, 민감정보 자동 탐지·등급 상향, 다운로드 감사, **해시 체인 감사 로그** |
| 보고서 | 11종 보고서 × PDF/**DOCX**/XLSX/CSV/JSON, 기준일·범위·산식·미측정·제한사항 포함 |
| LLM 트레이스 | **내장 트레이스(LangSmith 대체)**: Python SDK(@traceable)·REST 수집, 실행 트리, 사람 평가, 트레이스 → 평가 데이터셋, 오류율·P95·토큰/비용 지표, 마스킹·보존기간 |
| AI Copilot | 실패 분석, 결함 분류·유사 결함, 테스트 케이스 초안, 테스트 데이터 후보, 보고서 요약, 지표 변화 설명, 품질 위험·누락 점검 — **제안만, 확정은 사람**. 로컬 LLM(Ollama/vLLM), 대체 모델·토큰/비용 추적, 전송 전 마스킹 |
| 알림 | 화면 알림 + **이메일(SMTP)**·**프로젝트 Webhook**(HMAC 서명), 사용자별 이벤트 구독, 발송 재시도 |

## 빠른 시작

### 1) 개발/체험 (Python 3.10+)
```bash
pip install -r requirements.txt
python -m axqa serve            # http://localhost:8080
```
처음 실행하면 `data/INITIAL_ADMIN_PASSWORD.txt` 에 관리자(`admin`) 초기 비밀번호가 생성됩니다. 첫 로그인 시 변경해야 합니다.

### 2) Docker
```bash
docker run -d -p 8080:8080 -v axqa-data:/data ghcr.io/jhisking/ax-qa:latest
```
폐쇄망은 [Releases](../../releases) 의 `axqa-image-<버전>.tar.gz` 를 반입해 `docker load` 합니다.

### 3) 폐쇄망 오프라인 설치 (권장)
[Releases](../../releases) 에서 `axqa-offline-<버전>-linux.zip` 또는 `-windows.zip` 을 받아 반입합니다. 의존성 wheel 이 모두 들어 있어 인터넷이 필요 없습니다.
```bash
unzip axqa-offline-*-linux.zip && cd axqa-offline-*-linux && sudo ./install.sh      # systemd 서비스 등록
```
```powershell
Expand-Archive axqa-offline-*-windows.zip; cd axqa-offline-*-windows; .\install.ps1 -RegisterTask
```
자세한 내용: [설치 가이드](docs/operations/installation.md) · [설정](docs/operations/configuration.md) · [백업/복구](docs/operations/backup-restore.md) · [러너 구성](docs/operations/runner-setup.md)

## 아키텍처

```
브라우저(ES 모듈, 빌드 불필요) ──HTTP──▶ Flask API (/api/v1, RBAC·CSRF·감사)
                                         │
                ┌────────────────────────┼──────────────────────────┐
             services(업무 규칙)    integrations(도구 어댑터)     security(인증·암호화·마스킹)
                │                        │
         SQLite(WAL) + 객체 저장소   작업 큐(DB) → 워커 → 격리 러너 → 외부 도구 CLI/API
                                         │
                                  LLM Gateway(Ollama/OpenAI 호환, 마스킹)
```
- 기술 선택 근거: [ADR-0001 기술 스택](docs/decisions/ADR-0001-tech-stack.md), [ADR-0002 DB](docs/decisions/ADR-0002-database.md), [ADR-0003 작업 큐](docs/decisions/ADR-0003-job-queue.md), [ADR-0004 화면](docs/decisions/ADR-0004-frontend.md), [ADR-0005 점수](docs/decisions/ADR-0005-scoring.md)
- 상세: [시스템 아키텍처](docs/architecture/system-architecture.md), [보안 아키텍처](docs/architecture/security-architecture.md), [API 명세(OpenAPI)](docs/api/openapi.yaml), [데이터 사전](docs/database/data-dictionary.md)

## 저장소 구조
```
axqa/
  api/            REST 엔드포인트(Blueprint) — 입력 검증·권한 확인만
  services/       업무 로직(점수, 정책, 작업, 수집, 보고서, Copilot …)
  integrations/   도구 어댑터(도구별 1파일) + registry.py
  security/       RBAC, 비밀번호, 암호화, 마스킹
  migrations/     DB 스키마(SQL)
  web/static/     화면(HTML/CSS/JS, 외부 CDN 없음)
docs/             명세·ADR·추적표·연계·운영·API·DB 문서
deploy/           Dockerfile, compose, 설치 스크립트(Linux/Windows), systemd
runners/          도구별 러너 작업 폴더 예제
tests/            단위·API·통합·실제 Playwright 실행·브라우저 E2E
tools/gen_docs.py 코드에서 OpenAPI·데이터 사전 생성
```

## 확장하기 — 새 도구 연계 추가
1. `axqa/integrations/<tool>.py` 에 `ToolAdapter` 를 상속해 지원 기능(`capabilities`)과 `parse()`/`collect()`/`build_run()` 구현
2. `axqa/integrations/registry.py` 에 한 줄 등록
3. `tests/fixtures/` 에 실제 결과 샘플, `tests/test_parsers.py` 에 테스트 추가
4. `docs/integrations/<tool>.md` 에 버전·라이선스·연계 방식 기록

DB 저장·측정값 변환·점수 반영·화면 버튼은 공통 코드가 처리합니다. 자세한 규칙: [AGENTS.md](AGENTS.md), [연계 계약](docs/integrations/integration-contract.md)

## 테스트
```bash
pip install -r requirements-dev.txt
python -m pytest                      # 단위·API·통합(+ Playwright 설치 시 실제 브라우저 실행)
python tests/e2e/ui_smoke.py http://127.0.0.1:8080 '<초기비밀번호>'   # 화면 E2E
```
GitHub Actions 에서 Linux(Python 3.10/3.12/3.13)·Windows·Docker 를 매 커밋 검증합니다.

**실제 도구 통합 테스트**(`.github/workflows/integration-real.yml`): SonarQube·OWASP ZAP·Arize Phoenix·k6·promptfoo·DeepEval·Great Expectations·OpenLDAP·SMTP(mailpit)·Ollama 를 실제로 띄우고 `tests/integration_real/run.py` 가 AX-QA API 로만 연동을 끝까지 확인합니다(14단계).

## 현재 범위와 제한
구현·미구현 항목은 [요구사항 추적표](docs/requirements/traceability.md)에 그대로 표시합니다. 주요 제한:
- 유료 도구 Tosca·LangSmith 는 핵심 기능을 자체 구현(테스트 설계·체크리스트, 내장 트레이스 — ADR-0007). 원 제품은 결과 파일 연계만 유지
- 데스크톱/SAP 화면 자동화·녹화 재생은 범위 밖(웹은 Playwright). Phoenix 는 REST span 수집까지 지원(실제 서버로 검증)
- SAML/OIDC SSO, 외부 이슈관리(Jira 등) 양방향 연계는 후속(P2)
- 기본 DB 는 SQLite(소규모 팀·단일 서버 기준). 대규모 다중 서버는 ADR-0002 의 전환 계획 참고

## 라이선스
Apache License 2.0. 연계 대상 도구의 라이선스는 [라이선스 검토표](docs/integrations/license-review.md)를 확인하세요.
