# 장애 대응

| 증상 | 확인 | 조치 |
|---|---|---|
| 접속 불가 | `curl http://127.0.0.1:8080/readyz` | `systemctl status axqa`, `journalctl -u axqa` 확인 |
| 관리자 비밀번호 분실 | - | 다른 관리자가 '비밀번호 초기화'. 관리자가 없으면 서버 콘솔에서 `python -m axqa --data-dir <데이터> reset-password admin` |
| 작업이 QUEUED 에 머묾 | 시스템 상태 > 워커 | 내장 워커 사용 여부(AXQA_EMBEDDED_WORKER), 별도 워커 프로세스 실행 여부 |
| 작업 FAILED "허용되지 않은 실행 파일/작업 폴더" | 작업 상세 오류 | `AXQA_RUNNER_ALLOWED_EXECUTABLES` / `AXQA_RUNNER_ALLOWED_ROOTS` 설정 |
| 작업 FAILED "결과 파일이 생성되지 않았습니다" | 작업 상세 > 실행 로그 | 도구 오류 메시지 확인(의존성, 설정 파일 경로) |
| 연결 상태 ERROR | 도구 관리 > 오류 메시지 | URL·토큰·방화벽·인증서(verify_tls) 확인 |
| 비밀정보 복호화 실패 | 로그 | `master.key` 가 바뀌었는지 확인, 백업의 키로 복구 |
| 서버 오류(500) | 화면의 상관 ID | 서버 로그에서 상관 ID 검색 |
| PDF 한글 깨짐 | - | `AXQA_PDF_FONT` 에 TTF 글꼴(예: NanumGothic.ttf, malgun.ttf) 지정 |
