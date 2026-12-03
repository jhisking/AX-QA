# 외부 도구 연계 방식·라이선스 검토표

> 2026-12 기준 공개 정보로 정리한 검토 초안입니다. 도입 전 각 공식 사이트에서 사용 버전의 라이선스를 반드시 재확인하세요(명세 0장 규칙 3).
> AX-QA 는 이 도구들을 **포함·재배포하지 않고** 고객 환경에 설치된 도구를 호출하거나 결과 파일을 읽습니다.

| 도구 | 라이선스(요약) | 폐쇄망 무료 운영 | AX-QA 연계 방식 | 비고 |
|---|---|---|---|---|
| Playwright | Apache-2.0 | 가능 | CLI 실행(JUnit) · JUnit/JSON 가져오기 | 브라우저 바이너리 오프라인 반입 필요 |
| Promptfoo | MIT | 가능(로컬 모델 사용 시) | CLI 실행 · JSON 가져오기 | 텔레메트리·업데이트 확인을 환경변수로 끔 |
| SonarQube Community | LGPL-3.0 | 가능 | Web API 수집 · Webhook | 브랜치 분석 등은 상용 에디션 |
| Grafana k6 | AGPL-3.0 | 가능 | CLI 실행 · summary JSON 가져오기 | 별도 프로세스로 실행(코드 결합 없음) |
| OWASP ZAP | Apache-2.0 | 가능 | API 수집 · CLI 실행 · JSON/XML 가져오기 | 승인된 대상만 점검 |
| DeepEval | Apache-2.0 | 가능(로컬 Judge 모델) | CLI 실행 · TestRun JSON 가져오기 | Confident AI 클라우드 미사용 |
| Great Expectations (GX Core) | Apache-2.0 | 가능 | 스크립트 실행 · Validation JSON 가져오기 | GX Cloud 미사용 |
| Arize Phoenix | Elastic License 2.0 | 가능(셀프호스팅) | 연결 테스트 · Trace 링크 · 표준 JSON 가져오기 | 관리형 서비스로 재판매 불가 조건 확인 |
| LangSmith | 상용(SaaS 무료 플랜, Self-hosted 는 Enterprise) | **불가(무료 범위)** | 연결 테스트 · 표준 JSON 가져오기 | 선택 연계. 폐쇄망은 Phoenix 권장 |
| Tricentis Tosca | 상용 | 라이선스 보유 시 | JUnit 결과 가져오기 | 서버 API 연계는 라이선스·버전 확인 후 확장 |

## AX-QA 자체 의존성
Flask(BSD-3), Werkzeug(BSD-3), cryptography(Apache-2.0/BSD), openpyxl(MIT), reportlab(BSD), defusedxml(PSF), waitress(ZPL-2.1) — 모두 상용 제품 포함·재배포 가능한 허용형 라이선스입니다.
