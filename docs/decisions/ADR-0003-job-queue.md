# ADR-0003 실행 오케스트레이션: DB 기반 작업 큐 + 격리 러너

- 상태: 승인 (2026-12-03)

## 결정
- `jobs` 테이블을 큐로 사용한다. 워커는 `UPDATE ... WHERE status IN ('QUEUED','SCHEDULED')` 조건으로 작업을 원자적으로 가져간다(다중 워커 안전).
- 워커는 서버 내장 스레드(기본) 또는 별도 프로세스(`python -m axqa worker`, `AXQA_EMBEDDED_WORKER=false`)로 실행한다.
- 상태: QUEUED, SCHEDULED, RUNNING, COLLECTING, SUCCEEDED, PARTIAL, FAILED, TIMEOUT, CANCELLED, NOT_CONFIGURED (명세 4.6).
- 운영 원칙 구현: idempotency key(프로젝트 단위 유니크), 시간 제한, 사용자 취소, 재시도(지수 backoff), 도구 연계당 동시 실행 1건, 상관 ID, 워커 중단 시 stale 작업 FAILED 처리.

## 러너 보안
- 셸 없이 argv 로 실행, 실행 파일 허용 목록, 작업 폴더 허용 경로, 최소 환경변수만 전달, 비밀값은 어댑터가 지정한 환경변수로만 전달하고 로그에서 마스킹, 출력 크기 제한, (Linux) 메모리 상한.
- 더 강한 격리가 필요하면 워커를 별도 러너 서버 또는 컨테이너에서 실행한다(같은 DB·객체 저장소 공유).

## 대안
- Redis/RabbitMQ: 처리량은 높지만 폐쇄망 운영 구성 요소가 늘어난다. 작업 수가 초당 수십 건을 넘으면 `services/jobs.py` 의 `claim_next`/`submit` 을 브로커 구현으로 교체한다.
