"""AX-QA Platform — SI·AX 통합 품질관리 플랫폼.

패키지 구성(위에서 아래로 의존):
    api/           HTTP 엔드포인트(Flask Blueprint). 입력 검증과 권한 확인만 담당한다.
    services/      업무 로직. DB 접근과 규칙(점수, 게이트, 결함 상태 등)을 담당한다.
    integrations/  외부 도구 어댑터. 도구별 연결 테스트·실행·결과 파싱을 담당한다.
    security/      인증, 권한(RBAC), 비밀정보 암호화, 민감정보 마스킹.
    db.py          SQLite 연결과 마이그레이션.
"""

__version__ = "0.3.0"
