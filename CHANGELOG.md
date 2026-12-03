# 변경 이력

## 0.4.0 (2026-12-04) — 유료 도구 대체 기능(테스트 설계·LLM 트레이스), 체크리스트 자동 작성, 엑셀 산출물
- 화면 설계(UI 설계 지원): 항목 정의 + 와이어프레임 미리보기, HTML 스캔(Tosca XScan 대체), 화면정의서 엑셀 출력·가져오기
- 단위테스트 체크리스트 자동 작성: 경계값·동등분할·오류 추측 규칙, 위험 기반 우선순위, 모델 버전·결과 이어받기
- 업무 흐름 편집기(레인·단계·판단·시스템 연계·화면, 끌기·연결·검증·PNG 저장) → 통합테스트 체크리스트(경로 시나리오·분기·연계 실패·업무 이관·종료 상태·동시 처리)
- 체크리스트 운영: 결과 기록·일괄 적용·결함 등록·수동 항목·테스트 케이스 변환, 품질 지표(단위/통합 통과율·수행률)
- 엑셀 산출물: 표지·개정이력·요약(COUNTIF)·결과 목록 선택, 엑셀 결과 가져오기, 전체 묶음, 업무흐름 정의서
- 화면 모델 → Playwright 테스트 초안(실제 브라우저 실행 검증)
- 내장 LLM 트레이스(LangSmith 대체): Python SDK(tools/axqa_trace.py), 실행 트리, 피드백, 트레이스 → 평가 데이터셋, 기간 요약 지표, 마스킹·보존기간
- ADR-0007, AGENTS 규칙 2 예외(유료 상용 도구 핵심 기능 자체 구현)

## 0.3.0 (2026-12-04) — 미구현·부분 항목 완료, 실제 도구 통합 테스트
- 인증·보안: OTP 2단계 인증(관리자 필수 정책), LDAP/AD 로그인, 초대 링크(72h 1회용), 사용자·IP 요청 제한, SBOM(CycloneDX)
- 알림: SMTP 이메일·프로젝트 Webhook(HMAC 서명), 사용자별 이벤트×채널 구독, 발송 대기열·재시도·이력
- 운영: 증적 보존기간 자동 파기(법적 보존 제외), 품질 계획서 문서 버전·승인, 프로젝트 템플릿 5종·기존 프로젝트 복제
- 대시보드: 도구·커밋·테스트 유형·심각도 필터, Wilson 95% 신뢰구간·소표본 경고, DOCX 보고서
- AI 평가: RAG Precision@K·Recall@K·MRR·nDCG·출처/거절 정확도, Agent 도구 순서(LCS)·과도 호출·HITL 준수, Phoenix span 수집(오류율·P95·토큰)
- Copilot: 테스트 데이터 후보, 지표 변화 설명, 품질 위험·누락 점검 / LLM 토큰·비용 추적, 분당 한도, 대체 모델
- 실제 도구 통합 테스트 워크플로: SonarQube·ZAP·Phoenix·k6·promptfoo·DeepEval·GX·OpenLDAP·mailpit·Ollama 14단계 PASS
- 수정: Phoenix 연결 테스트가 `/healthz` 만으로 성공 처리하던 문제(인증 사용 서버에서 수집 실패) → REST API 인증까지 확인
- 수정: 관리자 MFA 필수 정책에서 첫 로그인 비밀번호 변경이 막히던 문제, LLM 단가·대체 모델 설정이 저장되지 않던 문제, Windows 콘솔 한글 출력

## 0.2.0 (2026-12-04) — 참고 자료(AX 전환 QA 솔루션 TOP 3) 반영
- AX 핵심 지표 대시보드: AI 답변 정확도·근거 충실도·업무 성공률·P95 응답시간·AI 보안 공격 방어율·질문당 비용
- 신규 지표: AI_ATTACK_DEFENSE_RATE, AI_COST_PER_QUERY, AI_TOKENS_PER_QUERY, AI_LATENCY_P95_MS (Promptfoo·표준 JSON 수집)
- 테스트 진척률·결함률 KPI
- CI/CD 연계: 프로젝트 API 토큰, tools/axqa_ci.py(결과 업로드·실행·작업 대기·배포 전 품질 게이트), Jenkinsfile·GitLab CI 예시
- 문서: 개발환경 스펙, CI/CD 연계, 참고 자료 요약


## 0.1.0 (2026-12-03) — 첫 릴리스(MVP)
- 인증·RBAC(9개 역할)·프로젝트 격리·감사 로그(해시 체인)
- 프로젝트·환경·참여자, 품질 정책 버전·승인, 점수·게이트(N/A/HOLD)
- 요구사항·추적표, 테스트 스위트·케이스·수동 실행
- 도구 연계 12종: Playwright, Promptfoo, SonarQube, k6, OWASP ZAP, DeepEval, Great Expectations, Arize Phoenix, LangSmith, Tosca, JUnit(범용), 표준 AI JSON
- 작업 큐·격리 러너(취소·재시도·시간 제한·idempotency), SonarQube Webhook
- AI 평가 데이터셋·평가 결과·비교, AI Copilot(로컬 LLM, 마스킹, 사람 승인)
- 결함 관리, 증적(SHA-256·민감정보 감지), 보고서 11종 × PDF/XLSX/CSV/JSON
- 폐쇄망 오프라인 설치 패키지(Linux/Windows), Docker 이미지, 백업/복구 CLI
