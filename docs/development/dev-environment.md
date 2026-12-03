# 개발환경 스펙

AX-QA Platform 을 개발·테스트·빌드하는 데 필요한 환경을 정리합니다. **모든 구성 요소는 무료·오픈소스**이며,
운영(설치) 환경과 개발 환경의 차이도 함께 적습니다.

## 1. 요약

| 구분 | 필수 | 선택(해당 기능 개발·검증 시) |
|---|---|---|
| 언어 런타임 | Python 3.10 ~ 3.13 | Node.js 18+ (권장 22 LTS) — Playwright 실행·화면 E2E |
| 백엔드 라이브러리 | Flask 3, cryptography, openpyxl, reportlab, defusedxml, waitress | - |
| DB | SQLite 3.35+ (Python 내장) | - |
| 화면 | 브라우저(Chrome/Edge 최신) — 빌드 도구 없음 | ESLint 9 (정적 검사) |
| 테스트 | pytest 8+ | Playwright(Python) 1.45+ + Chromium, Playwright(Node) 1.45+ |
| 문서 | - | MkDocs 1.6 + Material 9.5 (`mkdocs<2`) |
| 컨테이너 | - | Docker 24+ 또는 Podman 4+ |
| 형상관리·CI | Git 2.30+ | GitHub Actions(무료, 공개 저장소) |

## 2. 검증된 개발 환경(2026-12 기준)

이 저장소의 코드는 아래 조합에서 테스트를 모두 통과했습니다.

| 항목 | 버전 |
|---|---|
| OS | Ubuntu 24.04.5 LTS (x86_64) / Windows Server 2022(GitHub Actions windows-latest) |
| Python | 3.13.18 (로컬), 3.10 · 3.12 · 3.13 (CI) |
| Node.js / npm | 22.23 / 10.9 |
| SQLite | 3.53 |
| Flask / Werkzeug | 3.1.3 / 3.1.9 |
| cryptography | 50.0.1 |
| openpyxl / reportlab | 3.1.5 / 5.0.1 |
| defusedxml | 0.7.1 |
| pytest | 9.1.1 |
| Playwright (Python·Node) | 1.63.0, Chromium 내장 빌드 |
| MkDocs / Material | 1.6.1 / 9.7.7 |
| Git | 2.43 |

최소 버전 근거: Python 3.10(`X | None` 타입 표기), SQLite 3.35(부분 인덱스·`RETURNING` 미사용이므로 3.31 이상이면 동작), Flask 3.0(`app.json` 공급자).

## 3. 권장 하드웨어

| 용도 | CPU | 메모리 | 디스크 |
|---|---|---|---|
| 개발 PC | 4코어 | 8 GB (Playwright E2E 시 16 GB 권장) | SSD 20 GB |
| 운영 서버(소규모, 사용자 ~50) | 4 vCPU | 8 GB | 증적 보존량 + 50 GB |
| 러너 서버(부하·보안 테스트 분리 시) | 4~8 vCPU | 8~16 GB | 50 GB |
| 로컬 LLM(Copilot, 선택) | GPU 8 GB+ (예: RTX 3070) | 16 GB+ | 모델당 5~20 GB |

## 4. 개발 환경 설치

### Windows (PowerShell)
```powershell
winget install Python.Python.3.12 Git.Git OpenJS.NodeJS.LTS   # 또는 각 공식 설치 파일
git clone https://github.com/jhisking/AX-QA.git; cd AX-QA
py -3.12 -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m playwright install chromium            # 화면 E2E 테스트용(선택)
python -m pytest
python -m axqa serve                             # http://localhost:8080
```

### Linux / macOS
```bash
git clone https://github.com/jhisking/AX-QA.git && cd AX-QA
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m playwright install --with-deps chromium   # 선택
python -m pytest
python -m axqa serve
```

### 폐쇄망 개발 PC
인터넷 PC 에서 `pip download -r requirements-dev.txt -d wheels` 로 받은 wheel 을 반입해
`pip install --no-index --find-links wheels -r requirements-dev.txt` 로 설치합니다(운영 설치 패키지는 GitHub Releases 의 offline zip 사용).

## 5. 개발 명령

| 목적 | 명령 |
|---|---|
| 개발 서버(내장 워커 포함) | `python -m axqa --data-dir ./data serve --port 8080` |
| 워커만 별도 실행 | `AXQA_EMBEDDED_WORKER=false` 서버 + `python -m axqa worker` |
| DB 초기화·마이그레이션 | `python -m axqa init` (서버 시작 시에도 자동) |
| 전체 테스트 | `python -m pytest` |
| 실제 브라우저 Playwright 실행 테스트 | `npm i -g playwright && playwright install chromium` 후 `python -m pytest tests/test_runner_playwright.py` |
| 화면 E2E | 서버 실행 후 `python tests/e2e/ui_smoke.py http://127.0.0.1:8080 '<초기비밀번호>' shots/` |
| 화면 JS 정적 검사 | `npx eslint axqa/web/static/js` (선택) |
| API 명세·데이터 사전 재생성 | `python tools/gen_docs.py` |
| 문서 사이트 미리보기 | `pip install "mkdocs<2" mkdocs-material && mkdocs serve` |
| 오프라인 설치 패키지 생성 | `deploy/scripts/build_offline_bundle.sh all` (인터넷 필요) |
| 컨테이너 이미지 | `docker build -f deploy/docker/Dockerfile -t axqa:dev .` |
| 백업/복구 | `python -m axqa backup x.zip` / `python -m axqa restore x.zip --force` |

## 6. 개발용 IDE·설정 권장
- VS Code(무료) 또는 PyCharm Community: Python 인터프리터를 `.venv` 로 지정, 테스트 프레임워크 pytest.
- 들여쓰기: Python 4칸, JS 2칸, 줄 길이 120. 파일 인코딩 UTF-8, 줄바꿈 LF.
- 화면 코드는 인라인 스크립트·스타일 금지(CSP). 동적 값은 `html``` 템플릿으로 출력.
- 비밀값(.env, data/)은 커밋 금지(`.gitignore` 등록됨).

## 7. CI/CD (GitHub Actions, 무료)

| 워크플로 | 시점 | 내용 |
|---|---|---|
| `ci.yml` | main 푸시·PR | Linux(Python 3.10/3.12/3.13) 테스트, 실제 Chromium Playwright 실행, 화면 E2E(스크린샷 아티팩트), Windows 테스트, Docker 빌드·헬스체크 |
| `release.yml` | `axqa/__init__.py` 버전 변경 푸시 / v* 태그 | 테스트 → 오프라인 설치 zip(Linux/Windows) 생성·오프라인 설치 검증 → Docker 이미지 GHCR 푸시·tar 저장 → GitHub Release |
| `pages.yml` | docs 변경 푸시 | MkDocs 문서 사이트 빌드·GitHub Pages 배포 |

## 8. 연계 도구 개발·검증용 버전(러너)
| 도구 | 검증 방식 | 비고 |
|---|---|---|
| Playwright | 실제 실행(1.63) | CI 에서 매 커밋 실행 |
| SonarQube | 모의 API 서버(10.x 응답 형식) | 실제 서버 POC 필요 |
| Promptfoo / DeepEval / k6 / ZAP / Great Expectations | 공식 결과 형식 샘플(tests/fixtures) | 러너에 CLI 설치 후 POC 필요 |
| Phoenix / LangSmith | 연결 테스트·표준 JSON | 실제 서버 POC 필요 |
| 로컬 LLM(Copilot) | 모의 Ollama 서버 | Ollama 0.x / vLLM OpenAI 호환 API |
