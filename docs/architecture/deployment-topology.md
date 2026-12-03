# 배포 토폴로지 (명세 3.3)

## A. 폐쇄망 온프레미스(기본)
- 1대 구성: AX-QA(웹+워커) + 도구 CLI(러너) + 데이터 폴더. 소규모 사업(사용자 ~50명)에 적합.
- 2~3대 구성: 웹 서버 / 러너 서버(부하·보안 테스트 분리) / 사내 LLM 서버(Ollama·vLLM). 데이터 폴더는 공유 스토리지.
- 내부 Git/CI(Jenkins, GitLab)는 SonarQube Webhook·결과 파일 업로드 API 로 연계.

## B. 클라우드
- 컨테이너(`ghcr.io/jhisking/ax-qa`) + 영구 볼륨(/data). 사설 네트워크·IP allowlist, TLS 는 로드밸런서에서 종료.

## C. 혼합형
- 플랫폼·데이터는 내부망, 승인된 모델 API 만 사내 LLM Gateway 경유(`AXQA_ALLOW_EXTERNAL_LLM=true` + 프로젝트 승인).
- 외부 LLM 장애 시 Copilot 만 오류로 표시되고 핵심 플랫폼 기능은 그대로 동작(명세 Phase 5 완료 기준).
