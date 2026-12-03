# CI/CD 연계(Jenkins · GitLab CI) — 자동 실행·결과 수집·배포 승인 통제

참고 자료(AX 전환 QA 솔루션 TOP3) 3장의 "자동화 실행 및 결과 수집: Jenkins / GitLab CI / Python / API"와
"품질 판정 및 조치: 기준 미달 시 경고 · 결함 등록 · 재검증 · 배포 승인 통제"를 구현합니다.

1. **토큰 발급**: 프로젝트 상세 > CI/CD 연동 > 토큰 발급(프로젝트 관리자). 원문은 한 번만 표시, DB 에는 SHA-256 해시만 저장.
   토큰 권한: 결과 업로드·도구 실행/수집·작업 조회·게이트 확인(`project.read, integration.read, test.execute, ai.execute, report.read`) ∩ 발급자 권한.
2. **클라이언트**: `tools/axqa_ci.py` (Python 표준 라이브러리만 사용)
   - `upload --integration ID --file results.xml --commit SHA --wait`
   - `run --integration ID --wait` / `collect --integration ID --wait`
   - `gate --project ID --allow PASS,WARN` → 통과 0, 미통과 1(파이프라인 중단)
3. **API**: `Authorization: Bearer axqa_…` 헤더. `GET /api/v1/projects/{id}/gate?allow=PASS,WARN` 응답 `{gate_status, passed, total_score, reasons[]}`.
4. 예시: `runners/examples/ci/Jenkinsfile`, `runners/examples/ci/gitlab-ci.yml`

게이트 확인은 승인된 품질 정책에 따른 규칙 판정이며, AI 가 배포를 승인하지 않습니다. 최종 배포 승인은 담당자가 합니다.
