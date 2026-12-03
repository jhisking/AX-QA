# ADR-0002 데이터베이스: SQLite(WAL) 기본, PostgreSQL 전환 경로 유지

- 상태: 승인 (2026-12-03)

## 결정
- 기본 저장소는 SQLite 3 (WAL 모드, busy_timeout 30초, 외래키 ON).
- 대용량 원본 로그·증적은 DB BLOB 이 아니라 객체 저장소(로컬 디스크/NAS, `data/objects`)에 둔다(명세 8.2).
- 모든 SQL 은 `axqa/db.py` 헬퍼(파라미터 바인딩)로 실행하고 표준 SQL 위주로 작성한다.

## 근거
- 폐쇄망 단일 서버, 동시 사용자 수십 명·실행 작업 수천 건/일 규모에서 SQLite WAL 은 충분하다.
- 설치 시 DB 서버가 필요 없고 백업은 `python -m axqa backup`(온라인 스냅샷) 한 번으로 끝난다.

## 한계와 전환 기준
- 동시 쓰기가 많은 대규모(예: 동시 사용자 200명 이상, 여러 서버 이중화) 환경에는 부적합.
- 전환 시: `db.py` 를 PostgreSQL 드라이버로 교체하고 마이그레이션 SQL 을 방언에 맞게 추가한다(서비스 계층 변경 최소화). SQLite 전용 구문 사용 위치: `strftime`, `INSERT ... SELECT`, 부분 인덱스(`WHERE`) — 모두 PostgreSQL 에서도 지원되거나 대체 구문이 있다.
