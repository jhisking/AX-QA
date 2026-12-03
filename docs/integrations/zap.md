# OWASP ZAP 연계
- 어댑터: `axqa/integrations/zap.py` · 기능: 연결 테스트·API 수집(`/JSON/core/view/version/`, `/JSON/core/view/alerts/?baseurl=`), CLI 실행(`zap.sh -cmd -quickurl … -quickout …json`), JSON/XML 리포트 가져오기
- 위험도: riskcode 3/2/1/0 → HIGH/MEDIUM/LOW/INFO (ZAP 에는 Critical 이 없음)
- URL 의 사용자정보·민감 쿼리 값은 제거하고, 증거 문자열은 마스킹해 저장
- 같은 (플러그인, 이름, 위치)는 하나의 취약점으로 관리. 전체 재점검에서 사라지면 RESOLVED, 다시 나타나면 OPEN(재발)
- 실행 차단 조건: `scan_approved=true`(보안 담당자 승인) 가 아니면 실행하지 않음
