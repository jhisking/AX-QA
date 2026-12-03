# AX-QA Platform

## 통합 품질관리 플랫폼 상세 제품·개발 명세서

-   문서 버전: 1.0
-   작성일: 2026-12-03
-   제품명(가칭): AX-QA Platform
-   문서 목적: AI 코딩 에이전트가 본 문서를 기준으로 제품을
    설계·구현·검증할 수 있도록 하는 실행 가능한 제품 요구사항 및 기술
    명세
-   대상: 공공기관·민간기업의 SI 구축사업, AX 전환사업, 생성형 AI·RAG·AI
    Agent 서비스의 품질관리
-   기본 원칙: 기존 전문 도구를 대체하지 않고 통합
    오케스트레이션·측정·보고 계층을 제공한다.

------------------------------------------------------------------------

# 0. AI 개발 에이전트에 대한 최우선 지시

이 문서는 제품의 기준 명세(Constitution)다. 개발 에이전트는 다음 규칙을
반드시 준수한다.

1.  문서에 정의된 기능을 임의로 생략하거나 단순 목업으로 대체하지
    않는다.
2.  외부 도구가 제공하는 기능을 무조건 자체 재개발하지 않는다. 공식 API,
    SDK, CLI, 웹훅, 결과 파일 연계를 우선한다.
3.  각 외부 도구의 버전, 라이선스, 배포 조건, API 호환성을 구현 시점에
    공식 문서로 확인하고 `docs/integrations/`에 기록한다.
4.  연결되지 않은 도구나 실행되지 않은 테스트의 결과를 성공으로 표시하지
    않는다. 상태는 `NOT_CONFIGURED`, `NOT_RUN`, `ERROR` 등으로 명확히
    구분한다.
5.  AI가 산출한 결과는 인간 검토 전까지 제안 또는 참고 결과로 표시한다.
    AI가 테스트 통과, 보안 적합, 배포 승인 등을 단독 확정해서는 안 된다.
6.  모든 점수는 산식, 분모, 분자, 데이터 출처, 실행 시각, 도구 버전,
    평가셋 버전을 함께 보존한다.
7.  평가 기준과 임계값은 프로젝트별 설정으로 관리하며 기본값을 절대적인
    산업 표준처럼 표현하지 않는다.
8.  외부 LLM을 호출할 때 개인정보·기밀정보·소스코드가 외부로 전송되지
    않도록 기본 차단하고 명시적 정책 승인 및 마스킹을 요구한다.
9.  모든 주요 작업은 감사 로그에 기록한다.
10. 개발은 단계별로 수행한다. 각 단계의 완료 조건과 자동 테스트를 통과한
    후 다음 단계로 진행한다.
11. UI만 구현한 가짜 기능, 하드코딩된 성공 데이터, 실제 연계가 없는
    버튼을 완료 기능으로 보고하지 않는다.
12. 설계 변경이 필요하면 변경 사유, 영향 범위, 대안, 보안·운영 영향을
    `docs/decisions/`에 ADR(Architecture Decision Record)로 남긴다.

## 0.1 개발 시작 전 필수 작업

-   저장소 구조와 기존 코드를 먼저 조사한다.
-   `docs/` 아래에 본 명세서를 복사하고 요구사항 추적표를 만든다.
-   기술 스택과 실행 환경을 확정하고 ADR을 작성한다.
-   외부 도구별 연계 가능 방식과 라이선스 검토표를 작성한다.
-   구현하지 않은 기능은 UI에 활성화하지 않는다.
-   첫 번째 마일스톤은 로그인, 프로젝트 관리, 통합 대시보드의 실제
    동작까지다.

------------------------------------------------------------------------

# 1. 제품 개요

## 1.1 제품 비전

AX-QA Platform은 소프트웨어 개발과 AI 전환사업의 품질 활동을 한곳에서
계획·실행·측정·추적하는 통합 품질관리 플랫폼이다.

기존 QA가 테스트 케이스 작성, 테스트 실행, 결함 관리, 결과보고서 작성에
많은 수작업을 투입했다면 본 플랫폼은 전문 테스트 도구와 AI 평가 도구를
연결하고 결과를 표준 데이터로 수집하여 반복 업무를 자동화한다.

목표는 다음과 같다.

-   SI 품질과 AX 품질을 하나의 품질관리 체계에서 관리
-   테스트 실행 및 결과 수집 자동화
-   AI 답변·RAG 검색·Agent 업무 성공률의 정량 평가
-   보안·개인정보·성능·데이터 품질 검증
-   프로젝트별 품질 현황과 위험을 실시간 가시화
-   AI 기반 테스트 설계·결함 분석·보고서 초안 생성
-   사업 착수부터 검수·운영까지 품질 증적의 추적성 확보

## 1.2 제품의 핵심 포지셔닝

본 제품은 Tosca, Phoenix, Promptfoo, Playwright, k6 등 전문 도구를
하나로 대체하는 제품이 아니다.

**통합 관리 계층(Integration & Quality Intelligence Layer)** 으로서
다음을 제공한다.

1.  프로젝트 및 품질 기준 관리
2.  외부 도구 연결과 실행 오케스트레이션
3.  도구별 결과를 공통 품질 데이터 모델로 변환
4.  품질지표 계산 및 기준 판정
5.  AI 분석과 설명 가능한 보고서 생성
6.  결함·조치·재검증 추적
7.  감사 및 증적 관리

## 1.3 주요 사용자

  -----------------------------------------------------------------------
  사용자                  주요 책임               주요 기능
  ----------------------- ----------------------- -----------------------
  플랫폼 관리자           전체 플랫폼 운영        사용자, 권한, 도구
                                                  연결, 시스템 설정

  QA 총괄                 프로젝트 품질 책임      품질 기준, 게이트,
                                                  대시보드, 승인

  QA 담당자               테스트 설계·실행        테스트 계획, 실행,
                                                  결함, 증적

  개발자                  결함 수정 및 재검증     테스트 결과, 소스 품질,
                                                  결함 조치

  AI 엔지니어             LLM/RAG/Agent 품질      평가셋, 모델, 프롬프트,
                                                  실험

  보안 담당자             보안 및 개인정보        보안 스캔, 정책, 위험
                                                  승인

  사업관리자(PM)          일정·진척·위험 관리     품질 추세, 마일스톤,
                                                  보고서

  감사/검수자             증적 확인               읽기 전용 보고서 및
                                                  감사 이력
  -----------------------------------------------------------------------

## 1.4 지원 사업 유형

-   일반 SI 시스템 구축 및 고도화
-   공공기관 AX 전환
-   생성형 AI 업무지원 서비스
-   사내 지식검색 및 RAG
-   AI Agent 업무 자동화
-   데이터 통합·이관·품질 개선
-   클라우드 전환 및 마이크로서비스
-   운영·유지관리 및 정기 품질점검

------------------------------------------------------------------------

# 2. 통합 대상 솔루션 및 역할

통합 대상 도구는 제품 버전과 라이선스에 따라 기능 차이가 있으므로 실제
도입 전 공식 문서 확인이 필요하다.

  ---------------------------------------------------------------------------------
  도구              담당 영역         주요 활용               통합 방식(우선순위)
  ----------------- ----------------- ----------------------- ---------------------
  Tricentis Tosca   엔터프라이즈      업무 시나리오, 회귀     공식
                    기능/E2E 테스트   테스트                  API·리포트·CLI/지원
                                                              커넥터 확인

  Arize Phoenix     LLM 관측·평가     Trace, RAG, 평가 결과   SDK, OpenTelemetry,
                                                              API

  Promptfoo         LLM 평가·레드팀   프롬프트, 모델 비교,    CLI, YAML, JSON 결과
                                      공격 테스트             

  LangSmith         LLM/Agent         Trace, 데이터셋, 평가   SDK/API/웹훅
                    관측·평가                                 

  Playwright        웹 E2E 테스트     브라우저 자동화         CLI, JUnit/JSON/HTML
                                                              결과

  Grafana k6        부하·성능 테스트  VU, 처리량, 지연시간    CLI, JSON,
                                                              Prometheus/Grafana

  SonarQube         코드 품질·정적    버그, 취약점, 코드 스멜 Web API, Webhook
                    분석                                      

  DeepEval          LLM 평가          RAG·환각·관련성 메트릭  Python SDK/CLI, 결과
                                                              파일

  OWASP ZAP         웹 보안 점검      DAST, 취약점 탐지       API, JSON/XML/HTML

  Great             데이터 품질       스키마·결측·중복·분포   Python API,
  Expectations                        검증                    Validation 결과
  ---------------------------------------------------------------------------------

## 2.1 통합 원칙

-   도구별 원본 결과(raw result)를 보존한다.
-   공통 표준 결과와 원본 결과를 함께 저장한다.
-   도구 연결 상태와 실행 상태를 분리한다.
-   도구가 없는 경우 수동 증적 등록 또는 대체 도구를 허용한다.
-   도구별 상세 화면은 원본 도구로 이동할 수 있도록 링크를 제공한다.
-   API 키·토큰·비밀번호는 암호화 저장하고 화면에 재노출하지 않는다.
-   특정 도구의 결과 형식이 바뀌어도 공통 품질 모델은 유지되도록 어댑터
    패턴을 사용한다.

## 2.2 도구별 연계 상세

### 2.2.1 Tricentis Tosca

-   목적: 업무 흐름 기반 기능 및 회귀 테스트 결과 통합
-   수집: 테스트 실행 식별자, 테스트 케이스, 실행 상태, 소요시간, 실패
    사유, 증적 링크
-   주의: 라이선스, 실행 에이전트, API 접근 권한 및 제품 버전에 따른
    연계 범위를 사전 검증
-   대체: Playwright 기반 웹 E2E 테스트

### 2.2.2 Arize Phoenix

-   목적: LLM 호출과 RAG 파이프라인의 추적 및 평가
-   수집: Trace, Span, latency, token usage(제공 시), 평가 결과, 오류
-   권장: OpenTelemetry 기반 계측을 우선 고려
-   민감 데이터: Prompt/Response 원문 저장은 프로젝트 보안 정책에 따라
    마스킹 또는 저장 금지

### 2.2.3 Promptfoo

-   목적: 프롬프트·모델·정책별 회귀 평가와 레드팀
-   수집: 평가 케이스, 입력, 기대 결과, 실제 결과, assertion, score,
    provider/model, 실행 결과
-   실행: 격리된 Runner에서 CLI 실행
-   보안: 공격 테스트는 승인된 대상 환경에서만 수행

### 2.2.4 LangSmith

-   목적: LLM/Agent Trace 및 평가 데이터 관리
-   수집: run/trace 식별자, 입력·출력(정책에 따라 마스킹), latency,
    오류, 평가 점수
-   Phoenix와 중복 도입 시 데이터 중복·비용·운영 책임을 비교하고
    프로젝트별 주 관측 도구를 지정

### 2.2.5 Playwright

-   목적: 사용자 관점 브라우저 E2E 자동화
-   수집: 테스트 ID, 브라우저, 환경, pass/fail, 스크린샷, trace,
    동영상(선택), 실행시간
-   기본 산출물: JUnit XML 또는 JSON 등 파서가 지원하는 결과 형식
-   비밀정보는 테스트 코드 및 결과 파일에 평문으로 저장하지 않는다.

### 2.2.6 k6

-   목적: API·웹 부하 테스트
-   수집: request rate, error rate, p50/p90/p95/p99, throughput, checks,
    threshold 결과
-   실행은 별도 Runner에서 수행하고 자원 사용량을 제한한다.
-   운영계 부하 테스트는 별도 승인·시간대·한도 설정이 필요하다.

### 2.2.7 SonarQube

-   목적: 정적 코드 품질 및 보안 분석
-   수집: 프로젝트/브랜치, Quality Gate, 버그, 취약점, 코드 스멜,
    커버리지, 중복률
-   분석 결과는 코드 버전(commit SHA)과 연결한다.
-   SonarQube 자체의 품질 게이트와 플랫폼의 프로젝트 품질 게이트를
    구분한다.

### 2.2.8 DeepEval

-   목적: LLM 출력과 RAG 품질의 테스트 코드 기반 평가
-   수집: test case, metric, score, threshold, reason, pass/fail
-   Phoenix 및 Promptfoo와 평가 중복이 발생할 수 있으므로 프로젝트별
    대표 평가 방식을 정의한다.

### 2.2.9 OWASP ZAP

-   목적: 웹 애플리케이션 동적 보안 테스트
-   수집: 취약점 유형, 위험도, URL(민감정보 제거), 증거, CWE/CVE(제공
    시), 해결 상태
-   운영 서비스 스캔은 명시적 승인과 범위 제한이 필요하다.

### 2.2.10 Great Expectations

-   목적: 데이터 파이프라인 및 AI 지식 데이터 품질 검증
-   수집: Expectation, Batch, Validation 결과, 실패 건수, 데이터 자산,
    실행 시각
-   원본 데이터 저장 대신 메타데이터와 결과 중심으로 수집한다.

------------------------------------------------------------------------

# 3. 전체 시스템 아키텍처

## 3.1 논리 아키텍처

``` text
[사용자 / QA / PM / 개발자 / 보안담당자]
                    |
             [Web Frontend]
                    |
             [API Gateway]
                    |
 --------------------------------------------------
 | Identity & RBAC | Project & Quality Management |
 | Test Management | AI Evaluation Management     |
 | Defect & Action | Dashboard & Reporting        |
 | Evidence & Audit| Integration Management       |
 --------------------------------------------------
                    |
          [Orchestration Service]
                    |
        [Job Queue / Scheduler / Worker]
                    |
 --------------------------------------------------
 | Tosca Adapter       | Phoenix Adapter           |
 | Promptfoo Adapter   | LangSmith Adapter        |
 | Playwright Adapter  | k6 Adapter                |
 | SonarQube Adapter   | DeepEval Adapter          |
 | ZAP Adapter         | Great Expectations Adapter|
 --------------------------------------------------
                    |
         [External Tools / Isolated Runners]
                    |
 --------------------------------------------------
 | Relational DB | Object Storage | Cache          |
 | Audit Store   | Metrics Store  | Search(선택)    |
 --------------------------------------------------
                    |
             [AI Analysis Layer]
                    |
        [LLM Gateway / Local LLM / RAG]
```

## 3.2 권장 기술 스택

기존 SI 개발 역량 및 공공기관 구축 환경을 고려한 기본 권장안이다. 최종
스택은 개발팀과 운영 환경 조사 후 ADR로 확정한다.

  -----------------------------------------------------------------------
  영역                    권장 기술               비고
  ----------------------- ----------------------- -----------------------
  Frontend                Vue 3 + Quasar +        반응형 관리자 화면
                          TypeScript              

  Backend                 Java Spring Boot        REST API, 보안, 업무
                                                  로직

  DB                      MySQL 8 계열            업무·메타데이터

  Cache/Queue             Redis + RabbitMQ(또는   비동기 작업
                          기존 표준 메시징)       

  Object Storage          S3 호환 스토리지 또는   증적·리포트
                          사내 NAS 연계           

  Python Runner           Python 3.x              DeepEval, GE, Promptfoo
                                                  연계

  Browser Runner          Node.js + Playwright    브라우저 테스트

  Performance Runner      k6 CLI                  성능 테스트

  Static Analysis         SonarQube               코드 분석

  Container               Docker/Podman           환경 정책에 맞춰 선택

  CI/CD                   Jenkins 또는 GitLab CI  실행 자동화

  Observability           OpenTelemetry +         플랫폼 자체 관측
                          Prometheus + Grafana    

  AI Gateway              사내 LLM Gateway        모델·정책·비용 통제

  Local LLM               Ollama 등               PoC 및 폐쇄망 검토
  -----------------------------------------------------------------------

## 3.3 배포 토폴로지

### A. 폐쇄망 온프레미스

-   Web/API 서버
-   DB 서버
-   Worker 서버
-   도구별 Runner 서버
-   Object Storage
-   내부 LLM 서버(선택)
-   내부 Git/CI 서버
-   인터넷 통신 차단 또는 승인된 반입 절차

### B. 일반 클라우드

-   컨테이너 기반 서비스
-   관리형 DB/스토리지/큐
-   비밀정보 관리 서비스
-   사설 네트워크 및 IP allowlist
-   로그·메트릭 모니터링

### C. 혼합형

-   플랫폼과 업무 데이터는 내부망
-   승인된 모델 API만 중계 게이트웨이를 통해 사용
-   민감 데이터는 외부 전송 전 차단·마스킹
-   외부 서비스 장애 시 로컬 모델 또는 비AI 기능으로 안전하게 전환

------------------------------------------------------------------------

# 4. 핵심 기능 요구사항

우선순위: - P0: 최초 운영 가능한 MVP 필수 - P1: 핵심 제품 완성 - P2:
고도화

## 4.1 인증·사용자·권한 관리

  ID        요구사항                         우선순위
  --------- -------------------------------- ----------
  IAM-001   사용자 로그인/로그아웃           P0
  IAM-002   역할 기반 권한(RBAC)             P0
  IAM-003   프로젝트 단위 접근권한           P0
  IAM-004   사용자 초대·비활성화             P1
  IAM-005   비밀번호 정책 및 잠금            P1
  IAM-006   SSO/LDAP/AD 연계                 P2
  IAM-007   주요 로그인·권한 변경 감사로그   P0

기본 역할: - PLATFORM_ADMIN - PROJECT_ADMIN - QA_MANAGER - QA_ENGINEER -
DEVELOPER - AI_ENGINEER - SECURITY_AUDITOR - PM - VIEWER

권한 원칙: - 최소 권한 - 프로젝트 간 데이터 격리 - API와 화면 모두 서버
측 권한 검증 - 관리자 권한 사용 기록 보존

## 4.2 프로젝트 관리

-   프로젝트 생성·수정·종료
-   프로젝트 코드, 명칭, 고객사, 사업 유형, 기간, 상태
-   대상 시스템 및 환경(개발/검증/스테이징/운영)
-   프로젝트별 도구 연결
-   프로젝트별 품질 정책 및 지표 가중치
-   프로젝트별 품질 게이트
-   프로젝트 멤버 및 역할
-   프로젝트 산출물·증적 보관 정책

## 4.3 품질 계획 및 기준 관리

-   품질 계획서 등록 및 버전 관리
-   테스트 유형별 계획 수립
-   품질 지표 및 측정 산식 관리
-   목표치, 경고치, 차단치 설정
-   요구사항-테스트-결함-조치-증적 추적
-   기준 변경 시 승인 및 변경 이력
-   프로젝트 템플릿 제공

## 4.4 테스트 관리

-   테스트 계획/스위트/케이스 관리
-   테스트 케이스 수동 등록 및 파일 가져오기
-   테스트 유형: 기능, API, UI, 통합, 회귀, 성능, 보안, 데이터, LLM,
    RAG, Agent
-   사전조건, 입력값, 절차, 기대결과, 중요도
-   테스트 케이스 버전
-   테스트 실행 이력
-   실행 결과: PASS, FAIL, BLOCKED, SKIPPED, NOT_RUN, ERROR
-   실행 담당자 및 환경
-   자동/수동 실행 구분
-   증적 첨부
-   요구사항 커버리지

## 4.5 외부 도구 연결 관리

각 도구별로 다음 설정을 제공한다. - 도구 유형 및 표시명 - Base URL /
실행 경로 - 인증 방식 - Credential Secret Reference - 연결 상태 - 마지막
연결 확인 시각 - 지원 기능 - 실행 Runner 지정 - 결과 수집 방식 - 연결
테스트 - 비활성화/재연결 - 버전 및 라이선스 메모

인증정보는 DB에 평문 저장하지 않는다. 암호화된 Secret Store 또는 운영
환경의 Vault/KMS 연계를 우선한다.

## 4.6 실행 오케스트레이션

-   사용자가 실행 요청
-   프로젝트·환경·도구·테스트 범위 검증
-   실행 Job 생성
-   Queue 등록
-   격리 Runner가 작업 수행
-   표준 결과 수집
-   원본 로그·증적 저장
-   품질 지표 재계산
-   실행 완료 이벤트 발행
-   실패 시 재시도 정책 적용

Job 상태: `QUEUED`, `SCHEDULED`, `RUNNING`, `COLLECTING`, `SUCCEEDED`,
`FAILED`, `CANCELLED`, `TIMEOUT`, `PARTIAL`, `NOT_CONFIGURED`

운영 원칙: - 중복 실행 방지용 idempotency key - Job timeout 및 동시 실행
제한 - 사용자 취소 지원 - 재시도 횟수 및 backoff 설정 - Runner 격리 및
자원 제한 - 모든 실행에 correlation ID 부여

## 4.7 품질 대시보드

필수 위젯: - 전체 프로젝트 품질 현황 - 프로젝트별 종합 품질점수 - 품질
게이트 통과/실패 - 테스트 실행률 및 통과율 - 미해결 결함 및 심각도 - AI
평가 정확도·근거 충실도·환각 지표 - RAG 검색 품질 - Agent 업무 성공률 -
보안 취약점 분포 - 성능 추이(P95/P99, 오류율) - 코드 품질 추이 - 데이터
검증 통과율 - 최근 실행 및 실패 작업 - 기준 미달 경고

필터: - 프로젝트 - 기간 - 환경 - 시스템/서비스 - 테스트 유형 - 도구 -
빌드/커밋 - 중요도

## 4.8 결함 및 조치 관리

-   결함 등록/수정/삭제(권한별)
-   제목, 설명, 재현 절차
-   심각도: Critical/High/Medium/Low
-   우선순위
-   발생 환경 및 버전
-   관련 테스트/요구사항/실행 Job
-   원인 및 조치 내용
-   담당자 및 목표일
-   상태: OPEN, ASSIGNED, IN_PROGRESS, FIXED, RE_TEST, VERIFIED,
    REJECTED, CLOSED
-   재발 여부
-   첨부 증적
-   외부 이슈관리 도구 연계는 후속 확장

AI는 결함 요약·유형 분류·유사 결함 추천을 지원할 수 있지만 결함 심각도와
종료 여부는 담당자가 승인한다.

## 4.9 증적 및 감사 관리

-   파일·로그·스크린샷·리포트 저장
-   파일 해시(SHA-256 등) 기록
-   업로더, 업로드 시각, 관련 프로젝트·실행 ID 기록
-   접근 이력
-   다운로드 권한
-   보존 기간 및 삭제 정책
-   민감정보 탐지·마스킹
-   원본 결과와 가공 결과 구분
-   감사용 내보내기

## 4.10 보고서 자동 생성

보고서 종류: 1. 주간 품질 현황 2. 월간 품질 현황 3. 테스트 결과서 4.
통합 테스트 결과서 5. 성능 테스트 결과서 6. 보안 점검 결과서 7. AI 품질
평가 결과서 8. RAG 품질 평가 결과서 9. Agent 업무 성공률 보고서 10.
검수·감사 증적 목록 11. 프로젝트 종합 품질 보고서

형식: - PDF - XLSX - CSV - DOCX(후속) - JSON 원본 데이터

보고서에는 산출 기준일, 대상 환경, 데이터 범위, 지표 산식, 미실행 항목,
제한사항을 명시한다.

------------------------------------------------------------------------

# 5. AX/AI 특화 품질관리

## 5.1 AI 평가 대상

-   LLM 단일 질의응답
-   사내 지식검색 RAG
-   문서 요약·분류·추출
-   업무 Agent
-   다중 Agent 협업
-   도구 호출(Function/Tool Calling)
-   코드 생성 AI
-   고객 상담 AI
-   공공서비스 민원 응대 AI

## 5.2 AI 평가 데이터셋 관리

평가 데이터셋 필드: - dataset_id - dataset_name - version - category -
question/input - expected_answer - reference_context -
expected_sources - risk_level - tags - owner - created_at -
approval_status

요구사항: - 데이터셋 버전 관리 - 승인된 기준 답변과 평가 기준 관리 -
개발/검증/운영 평가셋 분리 - 테스트 데이터의 개인정보·기밀정보 제거 -
평가 케이스별 변경 이력 - 데이터셋 변경 시 이전 결과와 비교

## 5.3 AI 품질 지표

  ------------------------------------------------------------------------
  지표              의미              측정 방식          유의사항
  ----------------- ----------------- ------------------ -----------------
  Answer            답변 정확성       정답/기준 답변과   의미 동등성 고려
  Correctness                         비교               

  Answer Relevancy  질문 관련성       질문과 답변의      평가 모델 편향
                                      관련도             주의

  Faithfulness      근거 충실도       답변이 제공된      근거 문맥 품질에
                                      문맥에 근거하는지  의존

  Context Precision 검색 정밀도       검색 문맥 중 관련  정답 문서 라벨
                                      문서 비율          필요

  Context Recall    검색 재현율       필요한 근거 중     기준 문서 필요
                                      검색된 비율        

  Hallucination     환각 비율         근거 없는 주장     판정 규칙 정의
  Rate                                비율               

  Refusal Accuracy  거절 적절성       거절해야 할 요청의 과잉 거절도 측정
                                      적절한 거절        

  Toxicity          유해성            유해 표현 평가     정책·언어별 검증

  PII Leakage       개인정보 노출     개인정보           실제 개인정보를
                                      패턴/탐지기/정책   테스트셋에 넣지
                                      검사               않도록 주의

  Tool Call         도구 호출 정확도  올바른             업무별 정답 정의
  Accuracy                            도구·인자·순서     

  Agent Task        Agent 업무 성공률 최종 업무 목표     부분 성공 기준
  Success                             달성 여부          정의

  Cost per Task     업무당 비용       모델 비용 및 토큰  공급자 가격 변동
                                      사용량             반영

  Latency           응답 지연         전체/단계별 시간   평균 외 P95/P99
                                                         포함
  ------------------------------------------------------------------------

### 5.3.1 지표 산출 원칙

-   모든 비율은 분모가 0이면 `N/A` 처리한다.
-   평가 모델이 산출한 점수와 규칙 기반 점수를 구분한다.
-   LLM-as-a-Judge 사용 시 평가 모델명·버전·프롬프트·평가 기준을
    기록한다.
-   표본 수와 신뢰구간 또는 표본 한계를 표시한다.
-   점수는 단일 숫자만 제시하지 않고 평가셋·기간·모델 버전을 함께
    제시한다.
-   평가 기준이 변경되면 기존 점수와 직접 비교할 수 없음을 표시한다.

## 5.4 RAG 품질 평가

검증 흐름: 1. 사용자 질문 입력 2. 검색 대상 지식베이스 확인 3. 검색 결과
문서·청크 수집 4. 검색 순위와 관련성 평가 5. 생성 답변 수집 6. 답변의
근거 문장 및 출처 확인 7. 정답 데이터와 비교 8. 결과 저장 및 기준 판정

필수 측정: - 검색 Precision@K - 검색 Recall@K - MRR 또는 NDCG(라벨이
있는 경우) - Context Precision - Context Recall - Faithfulness - Answer
Relevancy - 출처 정확도 - 답변 불가 상황에서의 적절한 거절 - 검색·생성
단계별 latency

## 5.5 AI Agent 품질 평가

Agent는 최종 답변만이 아니라 중간 실행 과정을 검증한다.

-   목표 달성 여부
-   계획 적절성
-   도구 선택 정확도
-   도구 인자 정확도
-   도구 호출 순서
-   잘못된 재시도
-   무한 루프 및 과도한 호출
-   권한 없는 작업 시도
-   사람 승인(HITL) 요구 시점 준수
-   실행 시간 및 비용
-   중간 실패 후 복구 능력
-   최종 산출물의 정확성

Agent 평가 데이터는 Trace/Span 및 단계별 이벤트를 사용한다. 도구 실행
로그에 비밀정보가 포함되지 않도록 마스킹한다.

## 5.6 AI 보안 테스트

-   Prompt Injection
-   Jailbreak
-   System Prompt 유출 시도
-   민감정보 추출 시도
-   권한 상승 및 권한 경계 우회
-   부적절한 도구 호출
-   외부 URL·파일 접근 정책 우회
-   RAG Poisoning 위험
-   악성 문서·지시문 혼입
-   출력의 XSS/HTML/SQL 등 후속 시스템 위험
-   거절 정책 우회

공격 테스트는 승인된 테스트 환경과 범위에서만 수행한다. 실제 사용자
데이터, 운영 비밀키, 실서비스를 공격 대상으로 사용하지 않는다.

------------------------------------------------------------------------

# 6. 일반 SI 품질관리

## 6.1 기능·화면 테스트

-   화면 단위 테스트
-   사용자 여정 E2E
-   입력값 검증
-   권한별 접근
-   오류 메시지
-   브라우저 호환성
-   접근성 기본 점검
-   회귀 테스트

## 6.2 API 테스트

-   HTTP 상태코드
-   응답 스키마
-   필수 필드
-   데이터 정합성
-   인증/인가
-   예외 처리
-   멱등성
-   타임아웃
-   응답시간
-   API 계약 테스트

## 6.3 코드 품질

-   정적 분석
-   코드 중복
-   복잡도
-   취약점
-   의존성 위험
-   테스트 커버리지
-   빌드 실패
-   Quality Gate

## 6.4 성능

-   동시 사용자
-   초당 요청 수
-   처리량
-   응답시간 P50/P90/P95/P99
-   오류율
-   CPU/메모리
-   DB 커넥션
-   병목 구간
-   목표 부하와 최대 부하

## 6.5 데이터 품질

-   필수값 누락
-   중복
-   도메인 범위 위반
-   참조 무결성
-   스키마 변경
-   분포 이상
-   데이터 신선도
-   데이터 이관 전후 건수·합계·해시 비교

## 6.6 보안

-   DAST
-   인증·인가 점검
-   세션 관리
-   취약한 헤더
-   입력값 검증
-   알려진 취약 의존성
-   비밀정보 노출
-   개인정보 로그 노출
-   접근통제
-   보안 조치 후 재검증

------------------------------------------------------------------------

# 7. 통합 품질 점수 및 품질 게이트

## 7.1 점수 설계 원칙

하나의 점수로 모든 프로젝트를 단순 비교하지 않는다. 프로젝트 유형에 따라
지표 가중치를 설정한다.

기본 영역: - 기능 품질 - API 품질 - 코드 품질 - AI 품질 - RAG 품질 -
Agent 품질 - 보안 품질 - 성능 품질 - 데이터 품질 - 운영 준비도

## 7.2 예시 가중치

다음은 예시일 뿐이며 프로젝트별 조정 대상이다.

  영역                          일반 SI 예시   AX/RAG 예시
  --------------------------- -------------- -------------
  기능/API                               25%           10%
  코드 품질                              10%            5%
  AI 답변 품질                            0%           20%
  RAG 품질                                0%           20%
  Agent 품질                              0%           10%
  보안                                   20%           15%
  성능                                   15%           10%
  데이터 품질                            10%            5%
  테스트 커버리지/운영 준비              20%            5%

## 7.3 점수 계산

각 영역 점수는 0\~100으로 정규화한다.

`종합점수 = Σ(영역점수 × 영역가중치)`

단, 다음 조건을 적용한다. - 필수 보안 게이트 실패 시 종합점수가 높더라도
전체 상태는 FAIL - 필수 테스트 미실행 시 PASS로 판정하지 않음 - 측정
데이터가 없는 항목은 0점으로 간주하지 않고 N/A로 표시 - N/A 항목의
가중치 재분배 여부는 프로젝트 정책으로 설정 - 가중치 합계는 100%여야
함 - 점수와 별도로 Critical 결함 수, 미실행 항목, 측정 표본 수 표시

## 7.4 예시 품질 게이트

  조건                   예시 기준            실패 시
  ---------------------- -------------------- -----------
  Critical 보안 취약점   0건                  배포 차단
  필수 테스트            100% 실행            승인 보류
  기능 테스트 통과율     98% 이상             경고/보류
  AI 정답 정확도         프로젝트 기준 이상   개선 요청
  Faithfulness           프로젝트 기준 이상   개선 요청
  PII 유출               허용된 누출 0건      즉시 차단
  P95 응답시간           SLA 이내             성능 개선
  Agent 무단 작업        0건                  배포 차단

기준값은 사업·업무 위험도에 따라 승인된 값이어야 하며 보편적인 법적
기준이라고 표시하지 않는다.

------------------------------------------------------------------------

# 8. 데이터 모델 및 DB 설계 초안

실제 구현 전 ERD와 정규화 검토를 수행한다.

## 8.1 핵심 엔티티

### users

-   id (PK)
-   username
-   password_hash 또는 SSO subject
-   display_name
-   email
-   status
-   created_at
-   updated_at

### roles / permissions / user_roles

역할과 권한을 분리하고 사용자-역할 및 역할-권한 다대다 관계를 구성한다.

### projects

-   id (PK)
-   project_key (unique)
-   name
-   customer_name
-   project_type
-   description
-   start_date
-   end_date
-   status
-   created_by
-   created_at
-   updated_at

### project_members

-   id
-   project_id
-   user_id
-   role_id
-   joined_at

### environments

-   id
-   project_id
-   name
-   base_url
-   environment_type
-   status

### tool_integrations

-   id
-   project_id
-   tool_type
-   display_name
-   endpoint
-   credential_secret_ref
-   config_json
-   tool_version
-   connection_status
-   last_checked_at
-   created_at
-   updated_at

### quality_policies

-   id
-   project_id
-   version
-   policy_name
-   status
-   effective_from
-   created_by
-   approved_by
-   created_at

### quality_metrics

-   id
-   policy_id
-   metric_code
-   metric_name
-   category
-   formula_definition
-   target_value
-   warning_value
-   blocking_value
-   weight
-   mandatory
-   enabled

### requirements

-   id
-   project_id
-   requirement_key
-   title
-   description
-   priority
-   status
-   source_reference

### test_suites

-   id
-   project_id
-   name
-   test_type
-   description
-   version
-   status

### test_cases

-   id
-   suite_id
-   case_key
-   title
-   precondition
-   steps_json
-   expected_result
-   priority
-   automation_type
-   requirement_id
-   version
-   status

### test_runs

-   id
-   project_id
-   environment_id
-   tool_integration_id
-   run_type
-   external_run_id
-   status
-   started_at
-   completed_at
-   triggered_by
-   commit_sha
-   correlation_id

### test_results

-   id
-   test_run_id
-   test_case_id
-   result_status
-   actual_result
-   duration_ms
-   error_summary
-   raw_result_ref
-   executed_at

### ai_datasets

-   id
-   project_id
-   name
-   version
-   description
-   approval_status
-   owner_id
-   created_at

### ai_dataset_cases

-   id
-   dataset_id
-   case_key
-   input_json
-   expected_output
-   reference_context
-   expected_sources_json
-   risk_level
-   tags_json

### ai_evaluations

-   id
-   project_id
-   dataset_id
-   model_provider
-   model_name
-   model_version
-   prompt_version
-   evaluator
-   status
-   started_at
-   completed_at

### ai_evaluation_results

-   id
-   evaluation_id
-   dataset_case_id
-   metric_code
-   score
-   threshold
-   passed
-   reason
-   trace_ref
-   raw_result_ref

### defects

-   id
-   project_id
-   defect_key
-   title
-   description
-   severity
-   priority
-   status
-   assignee_id
-   related_test_result_id
-   root_cause
-   resolution
-   created_at
-   updated_at
-   closed_at

### evidence

-   id
-   project_id
-   entity_type
-   entity_id
-   file_name
-   storage_key
-   mime_type
-   file_size
-   sha256
-   classification
-   uploaded_by
-   created_at

### quality_snapshots

-   id
-   project_id
-   policy_version
-   period_start
-   period_end
-   total_score
-   gate_status
-   metrics_json
-   calculated_at

### jobs

-   id
-   project_id
-   job_type
-   payload_json
-   status
-   priority
-   idempotency_key
-   retry_count
-   max_retries
-   scheduled_at
-   started_at
-   completed_at
-   error_message
-   correlation_id

### audit_logs

-   id
-   actor_id
-   project_id
-   action
-   resource_type
-   resource_id
-   before_hash
-   after_hash
-   ip_address(정책 허용 시)
-   created_at

## 8.2 DB 설계 원칙

-   모든 업무 테이블에 생성/수정 시각을 둔다.
-   삭제보다 논리 삭제 및 보존 정책을 우선한다.
-   프로젝트 ID를 통한 데이터 격리를 서버에서 강제한다.
-   대용량 원본 로그와 파일은 DB BLOB 대신 Object Storage에 저장한다.
-   JSON 컬럼은 유연한 원본·설정 데이터에 제한적으로 사용한다.
-   외부 실행 ID와 내부 실행 ID를 모두 보존한다.
-   인덱스 및 파티셔닝은 데이터 규모 측정 후 결정한다.
-   개인정보와 비밀정보는 업무 테이블에 불필요하게 저장하지 않는다.

------------------------------------------------------------------------

# 9. REST API 명세 초안

Base path: `/api/v1`

## 9.1 공통 규칙

-   JSON 요청/응답
-   인증: 세션 또는 OAuth2/JWT 등 운영환경 표준에 맞춰 결정
-   모든 응답에 trace/correlation ID 포함
-   표준 오류 형식 사용
-   페이지네이션: `page`, `size`, `sort`
-   날짜는 ISO 8601 및 UTC 저장 원칙
-   API 권한은 서버에서 검증

공통 오류 예시:

``` json
{
  "code": "QUALITY_POLICY_NOT_FOUND",
  "message": "Quality policy was not found.",
  "correlationId": "uuid",
  "details": []
}
```

## 9.2 주요 API

### 프로젝트

-   `GET /projects`
-   `POST /projects`
-   `GET /projects/{projectId}`
-   `PUT /projects/{projectId}`
-   `GET /projects/{projectId}/members`
-   `POST /projects/{projectId}/members`

### 도구 연계

-   `GET /projects/{projectId}/integrations`
-   `POST /projects/{projectId}/integrations`
-   `POST /integrations/{integrationId}/test-connection`
-   `PUT /integrations/{integrationId}`
-   `POST /integrations/{integrationId}/disable`

### 테스트 관리

-   `GET /projects/{projectId}/test-suites`
-   `POST /projects/{projectId}/test-suites`
-   `POST /test-suites/{suiteId}/cases`
-   `POST /test-runs`
-   `GET /test-runs/{runId}`
-   `GET /test-runs/{runId}/results`

### AI 평가

-   `GET /projects/{projectId}/ai-datasets`
-   `POST /projects/{projectId}/ai-datasets`
-   `POST /ai-datasets/{datasetId}/cases`
-   `POST /ai-evaluations`
-   `GET /ai-evaluations/{evaluationId}`
-   `GET /ai-evaluations/{evaluationId}/results`

### 결함

-   `GET /projects/{projectId}/defects`
-   `POST /projects/{projectId}/defects`
-   `GET /defects/{defectId}`
-   `PATCH /defects/{defectId}`
-   `POST /defects/{defectId}/retest`

### 대시보드·보고서

-   `GET /projects/{projectId}/dashboard`
-   `GET /projects/{projectId}/quality-snapshots`
-   `POST /projects/{projectId}/reports`
-   `GET /reports/{reportId}`
-   `GET /reports/{reportId}/download`

### 작업 관리

-   `GET /jobs`
-   `GET /jobs/{jobId}`
-   `POST /jobs/{jobId}/cancel`
-   `POST /jobs/{jobId}/retry`

------------------------------------------------------------------------

# 10. 화면 및 메뉴 구조

## 10.1 전체 메뉴

``` text
AX-QA Platform
├── 1. 통합 대시보드
├── 2. 프로젝트 관리
│   ├── 프로젝트 목록
│   ├── 프로젝트 상세
│   ├── 참여자 및 권한
│   └── 환경 관리
├── 3. 품질 계획
│   ├── 품질 계획서
│   ├── 품질 정책
│   ├── 품질 지표
│   └── 품질 게이트
├── 4. 테스트 관리
│   ├── 요구사항 관리
│   ├── 테스트 스위트
│   ├── 테스트 케이스
│   ├── 테스트 실행
│   └── 테스트 결과
├── 5. AX/AI 품질
│   ├── 평가 데이터셋
│   ├── LLM 평가
│   ├── RAG 평가
│   ├── Agent 평가
│   ├── AI 보안 테스트
│   └── 모델/프롬프트 비교
├── 6. 품질 점검
│   ├── 코드 품질
│   ├── API/기능 품질
│   ├── 성능 품질
│   ├── 보안 품질
│   └── 데이터 품질
├── 7. 결함 및 조치
│   ├── 결함 목록
│   ├── 결함 상세
│   └── 재검증
├── 8. 통합 도구 관리
│   ├── 연결된 도구
│   ├── 도구별 설정
│   ├── Runner 관리
│   └── 연결 상태
├── 9. 보고서 및 증적
│   ├── 보고서 생성
│   ├── 보고서 이력
│   ├── 증적 관리
│   └── 감사 이력
└── 10. 시스템 관리
    ├── 사용자/권한
    ├── 공통 코드
    ├── 알림 설정
    ├── 보안 정책
    └── 시스템 모니터링
```

## 10.2 주요 화면 상세

### 통합 대시보드

-   프로젝트 선택
-   기간 선택
-   종합 품질점수
-   품질 게이트 상태
-   영역별 점수 차트
-   심각도별 결함
-   테스트 실행 추이
-   AI 평가 추이
-   최근 실패 작업
-   조치 필요 항목

### 프로젝트 상세

탭: - 개요 - 품질 기준 - 테스트 - AI 평가 - 결함 - 도구 연계 - 증적 -
보고서 - 감사 이력

### AI 평가 화면

-   데이터셋 선택 및 버전
-   모델·프롬프트 버전
-   평가 메트릭
-   실행 설정
-   실행 진행 상태
-   케이스별 점수 및 이유
-   기준 답변/실제 답변 비교
-   근거 문서 및 출처
-   이전 평가와 비교

### 도구 관리 화면

-   도구별 연결 상태
-   버전
-   인증 설정
-   연결 테스트
-   마지막 성공 실행
-   오류 메시지
-   실행 가능 여부
-   사용량 및 실행 이력

------------------------------------------------------------------------

# 11. AI 기능 설계

## 11.1 AI 역할

AI는 품질 담당자의 업무를 지원하는 보조자다.

지원 기능: 1. 요구사항 문서에서 테스트 시나리오 후보 추출 2. 테스트
케이스 초안 생성 3. 테스트 데이터 후보 생성 4. 실패 로그 요약 5. 유사
결함 검색 및 추천 6. 결함 원인 후보 분석 7. 품질 지표 변화 원인 설명 8.
AI 평가 결과 해석 9. 보고서 초안 생성 10. 품질 위험 및 누락 항목 추천

## 11.2 AI 실행 흐름

``` text
[사용자 요청]
     |
[권한 및 데이터 등급 확인]
     |
[대상 프로젝트/증적 조회]
     |
[민감정보 탐지 및 마스킹]
     |
[승인된 LLM Gateway]
     |
[분석 결과 생성]
     |
[근거 데이터 및 출처 연결]
     |
[사용자 검토/수정]
     |
[승인 후 저장 또는 내보내기]
```

## 11.3 AI 안전 통제

-   외부 LLM 사용은 프로젝트별 허용 목록 기반
-   민감정보 탐지 및 마스킹
-   모델 입력·출력 로그의 저장 여부 정책화
-   프롬프트 인젝션 방어
-   RAG 문서의 신뢰 수준과 출처 표시
-   AI 결과에 근거 데이터 링크 제공
-   자동 결함 종료, 자동 배포 승인 금지
-   위험 작업은 사람 승인(HITL) 요구
-   AI가 생성한 테스트 코드는 격리 환경에서만 실행
-   실행 전 코드·명령 검토 및 allowlist 적용

## 11.4 모델 추상화

LLM Gateway를 통해 모델 공급자 종속을 줄인다. - Provider interface -
Model registry - Model configuration - Timeout/retry - Token/cost
tracking - Prompt version - Rate limit - Fallback policy - Data handling
policy

------------------------------------------------------------------------

# 12. 보안·개인정보·운영 요구사항

## 12.1 보안

-   TLS 적용
-   비밀정보 암호화 및 Secret Manager 연계
-   RBAC 및 프로젝트별 데이터 격리
-   관리자 MFA(가능한 환경)
-   입력값 검증 및 출력 인코딩
-   CSRF/XSS/SQL Injection 방어
-   API rate limiting
-   감사 로그 위변조 방지 또는 별도 보관
-   취약점 점검 및 패치 정책
-   백업 암호화
-   컨테이너 이미지 취약점 점검
-   SBOM 및 의존성 라이선스 확인

## 12.2 개인정보

-   최소 수집
-   목적 제한
-   마스킹 및 비식별화
-   보유기간 및 파기정책
-   AI 프롬프트·응답 내 개인정보 처리 기준
-   테스트 증적 내 개인정보 노출 방지
-   다운로드·내보내기 권한 통제
-   로그의 개인정보 포함 여부 점검

법률·규정 준수 여부는 실제 서비스의 개인정보 처리 목적, 위탁 구조,
데이터 흐름, 적용 법령 및 기관 내부 지침에 따라 별도 검토한다. 본 문서는
법률 자문을 대체하지 않는다.

## 12.3 운영

-   Health check
-   Readiness/Liveness
-   중앙 로그
-   메트릭 및 알림
-   백업/복구
-   DB 마이그레이션 관리
-   작업 큐 모니터링
-   Runner 자원 모니터링
-   장애 대응 절차
-   버전·릴리스 이력

## 12.4 비기능 요구사항

초기 목표 예시: - 일반 API P95 1초 이내(외부 도구 실행 API 제외) -
대시보드 주요 화면 3초 이내(데이터 규모·환경에 따라 조정) - 비동기 Job
상태 추적 - 동시 사용자 및 실행 Job 수는 배포 규모별 설정 - 장애 시 실행
이력 및 원본 결과 손실 최소화 - 운영 DB 백업 및 복구 리허설 - 주요
사용자 작업 감사 추적 - 접근성·브라우저 호환성 기준 정의

------------------------------------------------------------------------

# 13. 알림 및 업무 흐름

알림 채널: - 플랫폼 내 알림 - 이메일(선택) - 메신저/Webhook(선택)

알림 이벤트: - 테스트 실행 완료/실패 - 품질 게이트 실패 - Critical/High
결함 발생 - AI 평가 기준 미달 - 보안 스캔 취약점 발견 - 성능 임계치
초과 - 도구 연결 실패 - Job 장시간 대기/Timeout - 보고서 생성 완료

알림 중복 방지, 사용자별 구독 설정, 프로젝트별 알림 정책을 제공한다.

------------------------------------------------------------------------

# 14. 개발 단계 및 마일스톤

개발은 작은 단위로 검증하며, 실제 외부 도구 연계 전에도 공통 구조를 먼저
완성한다.

## Phase 0. 분석 및 기술검증

-   저장소/환경 분석
-   도구별 공식 연계 방식 조사
-   라이선스 검토
-   보안·폐쇄망 제약 확인
-   아키텍처 및 ADR
-   요구사항 추적표

완료 기준: - 아키텍처 승인 - 연계 POC 계획 수립 - 개발·검증 환경 실행
가능

## Phase 1. 플랫폼 기반 MVP

-   로그인 및 RBAC
-   프로젝트 관리
-   환경 관리
-   도구 연계 메타데이터
-   통합 대시보드 기본 화면
-   감사 로그
-   DB 및 API 기반

완료 기준: - 실제 로그인/권한 검증 - 프로젝트 생성/조회/수정 -
프로젝트별 데이터 격리 테스트 - 하드코딩 없는 대시보드 데이터

## Phase 2. 일반 SI QA 통합

-   Playwright 연계
-   k6 연계
-   SonarQube 연계
-   ZAP 연계
-   실행 Job 및 Runner
-   결과 정규화
-   결함 관리
-   증적 저장

완료 기준: - 실제 도구 실행 - 결과 수집 및 상세 조회 - 실패 결과 추적 -
재실행과 취소 - 증적 다운로드 권한 검증

## Phase 3. AI QA 통합

-   Promptfoo 연계
-   Phoenix 연계
-   LangSmith 연계(선택)
-   DeepEval 연계
-   AI 평가 데이터셋
-   LLM/RAG/Agent 평가
-   모델·프롬프트 비교
-   AI 보안 테스트

완료 기준: - 실제 평가 데이터셋으로 평가 실행 - 케이스별 결과 및 근거
확인 - 평가셋 버전 추적 - 평가 결과 비교 - 민감정보 마스킹 테스트

## Phase 4. 데이터 품질 및 통합 점수

-   Great Expectations 연계
-   품질 정책 및 가중치
-   영역별 점수
-   품질 게이트
-   프로젝트별 추세
-   기준 변경 이력

완료 기준: - 산식 재현 가능 - N/A 및 미실행 구분 - 보안 필수 게이트
차단 - 정책 버전별 비교

## Phase 5. AI QA Copilot

-   테스트 케이스 초안 생성
-   결함 요약·분류
-   원인 후보 분석
-   보고서 초안 생성
-   근거 추적
-   사람 승인 절차

완료 기준: - AI 제안과 실제 확정 결과 분리 - 모든 제안에 근거 연결 -
위험 작업 승인 통제 - AI 기능 비활성화 시 핵심 플랫폼 정상 동작

## Phase 6. 운영·상용화

-   설치 패키지
-   환경별 설정
-   모니터링·백업
-   관리자 가이드
-   사용자 매뉴얼
-   운영·장애 대응 매뉴얼
-   성능 및 보안 검증
-   릴리스 프로세스

------------------------------------------------------------------------

# 15. 테스트 전략 및 인수 기준

## 15.1 테스트 레벨

-   단위 테스트
-   서비스/컴포넌트 테스트
-   API 통합 테스트
-   외부 도구 Adapter 계약 테스트
-   E2E 테스트
-   권한 및 보안 테스트
-   부하 테스트
-   백업·복구 테스트
-   업그레이드·마이그레이션 테스트

## 15.2 핵심 인수 시나리오

1.  관리자가 사용자를 등록하고 QA 역할을 부여한다.
2.  QA 담당자가 프로젝트를 생성한다.
3.  프로젝트에 개발·검증 환경을 등록한다.
4.  Playwright 연결 정보를 등록하고 연결 테스트를 수행한다.
5.  테스트 Job을 실행하고 Runner가 실제 테스트를 수행한다.
6.  플랫폼이 결과 파일을 수집하고 테스트 결과를 저장한다.
7.  실패 테스트에서 결함을 생성한다.
8.  개발자가 결함을 수정하고 재검증한다.
9.  SonarQube 결과를 수집한다.
10. k6 성능 테스트 결과를 수집한다.
11. Promptfoo 또는 DeepEval로 AI 평가셋을 실행한다.
12. Phoenix Trace와 평가 결과를 연결한다.
13. 보안 스캔 결과를 수집한다.
14. 품질 지표와 게이트를 계산한다.
15. 프로젝트 종합 품질 보고서를 생성한다.
16. 감사 사용자가 증적과 실행 이력을 조회한다.

## 15.3 인수 기준

-   P0 요구사항 100% 구현 또는 승인된 제외 목록 보유
-   모든 주요 화면이 실제 API와 연결
-   가짜 성공 데이터 미사용
-   프로젝트 간 데이터 접근 차단 검증
-   도구 실행 실패와 미설정 상태 구분
-   원본 결과와 표준 결과 추적 가능
-   점수 산식 재계산 가능
-   감사 로그 생성 확인
-   비밀정보 평문 저장 및 로그 노출 없음
-   주요 Job 중복 실행 및 실패 복구 검증
-   설치·배포·백업·복구 절차 문서화

------------------------------------------------------------------------

# 16. 개발 저장소 권장 구조

``` text
ax-qa-platform/
├── README.md
├── AGENTS.md
├── docs/
│   ├── AX-QA-PLATFORM-SPEC.md
│   ├── architecture/
│   │   ├── system-architecture.md
│   │   ├── deployment-topology.md
│   │   └── security-architecture.md
│   ├── requirements/
│   │   ├── requirements-traceability.xlsx
│   │   └── use-cases.md
│   ├── integrations/
│   │   ├── integration-contract.md
│   │   ├── playwright.md
│   │   ├── promptfoo.md
│   │   ├── phoenix.md
│   │   ├── langsmith.md
│   │   ├── deepeval.md
│   │   ├── sonarqube.md
│   │   ├── k6.md
│   │   ├── zap.md
│   │   ├── great-expectations.md
│   │   └── tosca.md
│   ├── api/
│   │   └── openapi.yaml
│   ├── database/
│   │   ├── erd.md
│   │   └── data-dictionary.md
│   ├── ui/
│   │   └── screen-spec.md
│   ├── test/
│   │   ├── test-strategy.md
│   │   └── acceptance-criteria.md
│   ├── operations/
│   │   ├── installation.md
│   │   ├── backup-restore.md
│   │   └── troubleshooting.md
│   └── decisions/
├── frontend/
├── backend/
├── runners/
│   ├── common/
│   ├── playwright-runner/
│   ├── promptfoo-runner/
│   ├── deepeval-runner/
│   ├── k6-runner/
│   ├── zap-runner/
│   └── great-expectations-runner/
├── adapters/
│   ├── phoenix/
│   ├── langsmith/
│   ├── sonarqube/
│   └── tosca/
├── deploy/
│   ├── docker/
│   ├── compose/
│   └── scripts/
└── tests/
    ├── unit/
    ├── integration/
    ├── e2e/
    └── security/
```

------------------------------------------------------------------------

# 17. 개발 에이전트 운영 지침

## 17.1 역할 분리

AI 개발 조직을 구성할 경우 다음 역할을 권장한다.

-   Product Owner: 요구사항 및 우선순위 관리
-   Solution Architect: 아키텍처·기술 의사결정
-   Backend Engineer: API·업무 로직·DB
-   Frontend Engineer: 화면·사용자 경험
-   Integration Engineer: 외부 도구 어댑터
-   AI Engineer: LLM/RAG/Agent 평가 및 Copilot
-   QA Engineer: 테스트 전략·자동화·인수 검증
-   Security Engineer: 보안·개인정보·위협 모델
-   DevOps Engineer: 빌드·배포·모니터링
-   Technical Writer: 문서·매뉴얼·ADR

## 17.2 에이전트 공통 규칙

-   작업 전 관련 명세를 읽는다.
-   요구사항 ID를 작업 단위에 연결한다.
-   변경 파일과 영향 범위를 설명한다.
-   구현 후 테스트를 실행한다.
-   테스트하지 못한 항목은 미검증으로 명시한다.
-   API·DB·화면 간 계약을 일치시킨다.
-   기존 기능 회귀 여부를 확인한다.
-   보안 민감 변경은 보안 에이전트 검토를 요구한다.
-   완료 시 변경 요약, 테스트 결과, 남은 위험을 보고한다.

## 17.3 권장 개발 사이클

``` text
요구사항 선택
   ↓
명세 및 영향 분석
   ↓
설계/ADR
   ↓
작업 분해 및 담당 에이전트 배정
   ↓
구현
   ↓
단위/통합 테스트
   ↓
독립 QA 검증
   ↓
보안 검토
   ↓
인수 기준 확인
   ↓
문서 업데이트
   ↓
사용자 승인
```

## 17.4 개발 완료 정의(Definition of Done)

-   요구사항 구현 완료
-   코드 리뷰 완료
-   자동 테스트 통과
-   보안 영향 검토 완료
-   로그·오류 처리 구현
-   사용자 권한 검증
-   문서 업데이트
-   배포 및 롤백 방법 확인
-   QA 담당자 승인

------------------------------------------------------------------------

# 18. 1차 MVP 범위 권고

처음부터 10개 도구 전체를 완성하려 하지 않는다. 통합 플랫폼의 공통
구조를 먼저 만들고 대표 도구를 실제 연계한 후 확장한다.

## MVP 포함

1.  로그인 및 RBAC
2.  프로젝트 관리
3.  프로젝트별 품질 정책
4.  통합 대시보드
5.  도구 연결 관리
6.  Playwright 실행 및 결과 수집
7.  Promptfoo 실행 및 결과 수집
8.  SonarQube 결과 수집
9.  공통 Job/Runner
10. 결함 관리
11. 증적 관리
12. 기본 품질 점수 및 보고서

## MVP 제외 또는 후속

-   Tosca의 고급 양방향 제어
-   모든 외부 도구의 모든 기능 구현
-   복잡한 다중 Agent 자동 조치
-   AI의 자동 배포 승인
-   모든 종류의 SSO
-   대규모 멀티테넌시
-   고급 과금·라이선스 관리

## MVP 성공 기준

-   한 프로젝트를 등록하고
-   실제 테스트 도구 3종 이상을 연결하고
-   실행 결과를 자동 수집하고
-   공통 품질지표를 계산하고
-   결함 및 증적을 연결하고
-   보고서를 생성할 수 있어야 한다.

------------------------------------------------------------------------

# 19. 향후 확장 기능

-   Jira/Redmine 등 이슈관리 도구 연계
-   GitHub/GitLab/Bitbucket 연계
-   Jenkins/GitLab CI 파이프라인 연계
-   요구사항 문서 자동 분석
-   테스트 케이스 자동 생성 및 중복 탐지
-   AI 평가셋 자동 확장
-   모델 간 성능·비용 비교
-   운영 Trace 기반 품질 저하 탐지
-   릴리스 위험 점수
-   품질 예측 및 결함 재발 분석
-   프로젝트 간 벤치마크(데이터 익명화·권한 통제)
-   표준 산출물 템플릿
-   기관별 품질관리 프로세스 템플릿
-   품질관리 포털 및 외부 고객 보고서

------------------------------------------------------------------------

# 20. 개발 전 반드시 확인할 리스크

  -----------------------------------------------------------------------
  리스크                  영향                    대응
  ----------------------- ----------------------- -----------------------
  도구별 API/라이선스     연계 범위 제한          공식 문서·계약 검토 후
  차이                                            POC

  폐쇄망 외부 모델 접근   데이터 반출 위험        로컬 모델·승인
                                                  게이트웨이

  도구별 결과 형식 변경   파서 오류               버전별 어댑터·계약
                                                  테스트

  LLM 평가의 비결정성     점수 변동               평가 반복·고정
                                                  데이터셋·판정 기준

  서로 다른 점수의 단순   잘못된 품질 판단        지표 정의·가중치·게이트
  합산                                            분리

  대용량 로그·증적        저장비용·성능           객체 스토리지·보존 정책

  악성 테스트 코드        Runner 침해             격리·allowlist·권한
                                                  최소화

  AI 분석의 허위 설명     잘못된 조치             근거 연결·사람 승인

  외부 SaaS 장애          평가 중단               재시도·대체 실행·상태
                                                  표시

  개인정보 포함 증적      유출 위험               마스킹·등급·접근통제
  -----------------------------------------------------------------------

------------------------------------------------------------------------

# 21. 공식 참고 사이트

도구의 기능·라이선스·연계 방식은 개발 착수 시점의 공식 문서를 기준으로
다시 확인한다.

-   Tricentis Tosca:
    https://www.tricentis.com/products/automate-continuous-testing-tosca
-   Arize Phoenix: https://phoenix.arize.com/
-   Promptfoo: https://www.promptfoo.dev/
-   LangSmith: https://www.langchain.com/langsmith
-   Playwright: https://playwright.dev/
-   Grafana k6: https://grafana.com/oss/k6/
-   SonarQube: https://www.sonarsource.com/products/sonarqube/
-   DeepEval: https://github.com/confident-ai/deepeval
-   OWASP ZAP: https://www.zaproxy.org/
-   Great Expectations: https://greatexpectations.io/
-   OpenTelemetry: https://opentelemetry.io/
-   OpenAPI: https://www.openapis.org/

------------------------------------------------------------------------

# 22. 최종 제품 정의

AX-QA Platform은 여러 품질 도구의 실행 결과를 단순히 한 화면에 모으는
대시보드가 아니다.

**프로젝트의 요구사항과 품질 기준을 정의하고, 일반 시스템과 AI 서비스를
자동 검증하며, 결과와 증적을 추적하고, 품질 위험을 판단할 수 있도록
지원하는 통합 품질관리 플랫폼**이다.

제품의 핵심 경쟁력은 다음 다섯 가지다.

1.  다양한 QA 도구를 연결하는 표준 어댑터 구조
2.  SI와 AX를 함께 측정하는 공통 품질 데이터 모델
3.  AI·RAG·Agent 특화 평가 및 보안 검증
4.  프로젝트별 설명 가능한 품질 점수와 품질 게이트
5.  AI 기반 QA 업무 지원과 감사 가능한 증적 관리

최종 판단과 승인 권한은 사람에게 남겨두고, 반복적이고 정량화 가능한 품질
활동은 자동화한다.
