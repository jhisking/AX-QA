# 설정(환경변수)

데이터 폴더의 `axqa.env`(KEY=VALUE) 또는 환경변수로 설정한다. 환경변수가 우선한다.

| 변수 | 기본값 | 설명 |
|---|---|---|
| AXQA_DATA_DIR | ./data | DB·증적·키·작업 폴더 위치 |
| AXQA_HOST / AXQA_PORT | 0.0.0.0 / 8080 | 수신 주소 |
| AXQA_ADMIN_PASSWORD | (자동 생성) | 최초 실행 시 admin 초기 비밀번호 |
| AXQA_SECRET_KEY | data/session.key 자동 생성 | 세션 서명 키 |
| AXQA_MASTER_KEY_FILE | data/master.key | 비밀정보 암호화 키 파일(분실 시 저장된 토큰 복호화 불가 — 별도 백업) |
| AXQA_COOKIE_SECURE | false | HTTPS 프록시 사용 시 true |
| AXQA_SESSION_HOURS | 8 | 세션 유효 시간 |
| AXQA_LOGIN_MAX_FAILURES / AXQA_LOGIN_LOCK_MINUTES | 5 / 15 | 로그인 잠금 정책 |
| AXQA_MAX_UPLOAD_MB | 200 | 업로드 최대 크기 |
| AXQA_EMBEDDED_WORKER | true | false 면 `python -m axqa worker` 를 별도 실행 |
| AXQA_WORKER_THREADS | 2 | 동시 실행 작업 수 |
| AXQA_JOB_TIMEOUT_SEC | 1800 | 기본 작업 시간 제한 |
| AXQA_RUNNER_ALLOWED_ROOTS | data/workspace | 러너 작업 폴더 허용 경로(`;` 구분) |
| AXQA_RUNNER_ALLOWED_EXECUTABLES | npx,node,playwright,promptfoo,k6,zap.sh,python,deepeval… | 러너 실행 파일 허용 목록(`,` 구분) |
| AXQA_RUNNER_MAX_MEMORY_MB | (없음) | Linux 러너 프로세스 메모리 상한 |
| AXQA_ALLOW_EXTERNAL_LLM | false | 외부(인터넷) LLM 전송 허용. 프로젝트 승인도 별도로 필요 |
| AXQA_PDF_FONT | (자동 탐색) | PDF 한글 글꼴(TTF) 경로. Windows 는 맑은 고딕 자동 사용 |

## AI Copilot(폐쇄망 로컬 LLM)
1. 내부 서버에 Ollama 또는 vLLM 을 설치하고 모델을 반입한다(예: qwen2.5:7b, EXAONE).
2. 시스템 관리 > AI·시스템 설정에서 공급자·URL·모델 입력, '내부망 모델' 체크, 연결 테스트.
3. 프로젝트 상세 > 수정 > 'AI Copilot 사용' 체크.
