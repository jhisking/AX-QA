# ADR-0001 기술 스택: Python(Flask) + 빌드 없는 ES 모듈 화면

- 상태: 승인 (2026-12-03, 제품 책임자 확인)
- 관련: 명세 3.2 권장 기술 스택, 0.1 "기술 스택과 실행 환경을 확정하고 ADR 작성"

## 배경
명세 3.2 는 Vue3+Quasar / Spring Boot / MySQL / Redis+RabbitMQ 를 *기본 권장안* 으로 제시하고 "최종 스택은 운영 환경 조사 후 ADR 로 확정" 하도록 했다.
제품 요구: ① 모두 무료 ② 공공기관 폐쇄망에서 그대로 설치·운영 ③ 확장·유지보수가 쉬운 읽기 쉬운 구조 ④ 여러 프로젝트에 재사용하는 상용 제품.

## 결정
| 영역 | 선택 | 이유 |
|---|---|---|
| Backend | Python 3.10+ / Flask 3 / waitress | 의존성 6개(모두 순수 Python 또는 표준 wheel). 오프라인 wheel 반입이 단순. DeepEval·Great Expectations·Promptfoo 결과 처리 등 AI 평가 생태계와 같은 언어 |
| Frontend | HTML + CSS + 표준 ES 모듈(빌드 도구 없음) | npm 빌드 체인 반입 불필요, CDN 의존 0, 소스 그대로 배포. 화면별 1파일(views/*.js) |
| DB | SQLite(WAL) — ADR-0002 | 별도 DB 서버 불필요. 백업=파일 1개 |
| Queue | DB 테이블 기반 작업 큐 — ADR-0003 | Redis/RabbitMQ 운영 부담 제거 |
| 차트 | 자체 SVG 차트(lib/charts.js) | 외부 라이브러리·CDN 없음 |
| 보고서 | reportlab(PDF), openpyxl(XLSX) | BSD/MIT, 오프라인 |

## 대안과 비교
- **Spring Boot + Vue3 (명세 권장안)**: SI 개발자에게 익숙하나 Maven/npm 의존성 수백 개를 폐쇄망에 반입·관리해야 하고, MySQL·Redis·RabbitMQ 운영 서버가 추가된다. 소규모 품질관리 조직의 설치·유지 비용이 크다.
- **FastAPI**: 비동기 장점이 있으나 이 제품의 병목은 외부 도구 실행(워커)이라 이점이 작고 의존성이 늘어난다.

## 영향
- 계층 분리(api/services/integrations/security)를 엄격히 유지해 향후 다른 프레임워크로 옮기더라도 services·integrations 는 재사용한다.
- 운영 규모가 커지면 ADR-0002/0003 의 전환 경로(PostgreSQL, 외부 큐)를 따른다.
- 보안: Flask 세션 쿠키(HttpOnly, SameSite=Strict) + CSRF 토큰 + CSP(self) 로 명세 12.1 충족.
