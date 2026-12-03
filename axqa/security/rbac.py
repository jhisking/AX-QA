"""역할·권한 카탈로그와 권한 판정.

권한 판정 규칙(명세 4.1):
- PLATFORM_ADMIN 플랫폼 역할은 모든 권한을 가진다(사용 기록은 감사 로그에 남는다).
- 그 외 사용자는 프로젝트 멤버십의 역할로만 해당 프로젝트 권한을 얻는다.
- 프로젝트 멤버가 아니면 프로젝트의 존재 자체를 알 수 없다(404 처리).
- 플랫폼 권한(project.create 등)은 user_roles 의 플랫폼 역할로 판정한다.

새 권한을 추가하려면 PERMISSIONS 와 ROLE_PERMISSIONS 만 수정하면 된다.
시작 시 sync_catalog()가 DB에 반영한다.
"""
from __future__ import annotations

from .. import db

PERMISSIONS: dict[str, str] = {
    # 플랫폼
    "user.manage": "사용자·플랫폼 역할 관리",
    "system.manage": "시스템 설정(LLM 게이트웨이 등) 관리",
    "project.create": "프로젝트 생성",
    "audit.read_all": "전체 감사 로그 조회",
    # 프로젝트
    "project.read": "프로젝트 조회",
    "project.update": "프로젝트 정보·환경 수정",
    "member.manage": "프로젝트 멤버 관리",
    "integration.read": "도구 연계 조회",
    "integration.manage": "도구 연계 등록·수정·연결 테스트",
    "policy.manage": "품질 정책 작성",
    "policy.approve": "품질 정책 승인",
    "test.manage": "요구사항·테스트 스위트·케이스 관리",
    "test.execute": "테스트 실행·결과 등록",
    "ai.manage": "AI 평가 데이터셋 관리",
    "ai.approve": "AI 평가 데이터셋 승인",
    "ai.execute": "AI 평가 실행",
    "defect.create": "결함 등록",
    "defect.update": "결함 조치 내용 수정",
    "defect.approve": "결함 심각도 확정·종료 승인",
    "finding.manage": "보안 점검 결과 상태 변경(위험 수용 등)",
    "evidence.upload": "증적 업로드",
    "evidence.download": "증적 다운로드",
    "evidence.download_sensitive": "민감 등급 증적 다운로드",
    "evidence.delete": "증적 삭제(논리)",
    "report.generate": "보고서 생성",
    "report.read": "보고서 조회·다운로드",
    "audit.read": "프로젝트 감사 이력 조회",
    "job.manage": "작업 취소·재시도",
    "copilot.use": "AI Copilot 제안 요청",
    "copilot.review": "AI Copilot 제안 승인·반려",
}

PLATFORM_ONLY = {"user.manage", "system.manage", "project.create", "audit.read_all"}

_ALL_PROJECT = [p for p in PERMISSIONS if p not in PLATFORM_ONLY]

ROLES: dict[str, tuple[str, str]] = {
    "PLATFORM_ADMIN": ("플랫폼 관리자", "전체 플랫폼 운영"),
    "PROJECT_ADMIN": ("프로젝트 관리자", "프로젝트 전체 관리"),
    "QA_MANAGER": ("QA 총괄", "품질 기준·게이트·승인"),
    "QA_ENGINEER": ("QA 담당자", "테스트 설계·실행·결함·증적"),
    "DEVELOPER": ("개발자", "결함 수정 및 재검증"),
    "AI_ENGINEER": ("AI 엔지니어", "LLM/RAG/Agent 품질"),
    "SECURITY_AUDITOR": ("보안 담당자", "보안·개인정보·위험 승인"),
    "PM": ("사업관리자", "품질 추세·보고서"),
    "VIEWER": ("감사/검수자", "읽기 전용"),
}

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "PLATFORM_ADMIN": list(PERMISSIONS),
    "PROJECT_ADMIN": _ALL_PROJECT + ["project.create"],
    "QA_MANAGER": [p for p in _ALL_PROJECT if p != "member.manage"] + ["project.create"],
    "QA_ENGINEER": [
        "project.create", "project.read", "integration.read", "integration.manage", "policy.manage",
        "test.manage", "test.execute", "ai.execute", "defect.create", "defect.update",
        "evidence.upload", "evidence.download", "report.generate", "report.read",
        "job.manage", "copilot.use",
    ],
    "DEVELOPER": [
        "project.read", "integration.read", "test.execute", "defect.create", "defect.update",
        "evidence.upload", "evidence.download", "report.read", "copilot.use",
    ],
    "AI_ENGINEER": [
        "project.read", "integration.read", "integration.manage", "ai.manage", "ai.execute",
        "test.execute", "defect.create", "evidence.upload", "evidence.download", "report.read",
        "report.generate", "job.manage", "copilot.use",
    ],
    "SECURITY_AUDITOR": [
        "project.read", "integration.read", "defect.create", "defect.approve", "finding.manage",
        "evidence.download", "evidence.download_sensitive", "report.read", "report.generate", "audit.read",
    ],
    "PM": ["project.read", "integration.read", "report.read", "report.generate"],
    "VIEWER": ["project.read", "integration.read", "report.read", "evidence.download", "audit.read"],
}


def sync_catalog() -> None:
    """코드의 역할·권한 정의를 DB에 반영한다(멱등)."""
    with db.transaction():
        for code, desc in PERMISSIONS.items():
            if not db.one("SELECT id FROM permissions WHERE code = ?", [code]):
                db.insert("permissions", {"code": code, "description": desc})
        for code, (name, desc) in ROLES.items():
            row = db.one("SELECT id FROM roles WHERE code = ?", [code])
            role_id = row["id"] if row else db.insert("roles", {"code": code, "name": name, "description": desc})
            db.execute("DELETE FROM role_permissions WHERE role_id = ?", [role_id])
            for perm in ROLE_PERMISSIONS[code]:
                perm_id = db.scalar("SELECT id FROM permissions WHERE code = ?", [perm])
                db.execute(
                    "INSERT INTO role_permissions (role_id, permission_id) VALUES (?, ?)", [role_id, perm_id]
                )


def role_id(code: str) -> int:
    rid = db.scalar("SELECT id FROM roles WHERE code = ?", [code])
    if rid is None:
        raise ValueError(f"알 수 없는 역할: {code}")
    return rid


def platform_roles(user_id: int) -> list[str]:
    return [
        r["code"]
        for r in db.query(
            "SELECT r.code FROM user_roles ur JOIN roles r ON r.id = ur.role_id WHERE ur.user_id = ?",
            [user_id],
        )
    ]


def is_platform_admin(user_id: int) -> bool:
    return "PLATFORM_ADMIN" in platform_roles(user_id)


def platform_permissions(user_id: int) -> set[str]:
    roles = platform_roles(user_id)
    perms: set[str] = set()
    for code in roles:
        perms.update(ROLE_PERMISSIONS.get(code, []))
    if "PLATFORM_ADMIN" not in roles:
        perms &= PLATFORM_ONLY  # 플랫폼 역할은 플랫폼 권한만 부여한다.
    return perms


def project_role(user_id: int, project_id: int) -> str | None:
    return db.scalar(
        "SELECT r.code FROM project_members pm JOIN roles r ON r.id = pm.role_id "
        "WHERE pm.user_id = ? AND pm.project_id = ?",
        [user_id, project_id],
    )


def project_permissions(user_id: int, project_id: int) -> set[str]:
    if is_platform_admin(user_id):
        return set(PERMISSIONS)
    role = project_role(user_id, project_id)
    if role is None:
        return set()
    return set(ROLE_PERMISSIONS.get(role, [])) - PLATFORM_ONLY


def visible_project_ids(user_id: int) -> list[int] | None:
    """None 이면 전체(플랫폼 관리자)."""
    if is_platform_admin(user_id):
        return None
    return [r["project_id"] for r in db.query("SELECT project_id FROM project_members WHERE user_id = ?", [user_id])]
