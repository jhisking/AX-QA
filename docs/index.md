# AX-QA Platform 문서

SI·AX 통합 품질관리 플랫폼 문서입니다. 소스: [github.com/jhisking/AX-QA](https://github.com/jhisking/AX-QA)

- 처음이라면: [설치 가이드](operations/installation.md) → [사용자 매뉴얼](user-guide.md)
- 개발·확장: [시스템 아키텍처](architecture/system-architecture.md), [도구 연계 계약](integrations/integration-contract.md), [기술 결정(ADR)](decisions/ADR-0001-tech-stack.md)
- 검수·감리: [요구사항 추적표](requirements/traceability.md), [인수 기준](test/acceptance-criteria.md), [보안 아키텍처](architecture/security-architecture.md)
- 기준 명세: [AX-QA Platform 명세서](AX-QA-PLATFORM-SPEC.md)

## 핵심 원칙
1. 전문 도구를 대체하지 않고 **연계·측정·보고 계층**을 제공한다.
2. 연결·실행되지 않은 것을 성공으로 표시하지 않는다(N/A, HOLD, NOT_CONFIGURED).
3. 모든 점수는 산식·분자/분모·출처·버전과 함께 재현 가능하다.
4. AI 는 제안만 하고, 확정·승인은 사람이 한다.
5. 모두 무료·오픈소스이며 폐쇄망에서 그대로 운영할 수 있다.
