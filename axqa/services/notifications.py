"""플랫폼 내 알림(명세 13장). 같은 dedup_key 알림은 사용자당 한 번만 만든다.

이메일·메신저(Webhook) 채널은 notify_* 함수에 채널 어댑터를 추가하는 방식으로 확장한다.
"""
from __future__ import annotations

from .. import db

# 이벤트 → 알림을 받을 프로젝트 역할(None 이면 모든 멤버)
EVENT_ROLES: dict[str, set[str] | None] = {
    "JOB_FAILED": None,
    "JOB_SUCCEEDED": None,
    "GATE_FAILED": None,
    "DEFECT_CRITICAL": None,
    "SECURITY_FINDING": {"PROJECT_ADMIN", "QA_MANAGER", "SECURITY_AUDITOR", "DEVELOPER"},
    "INTEGRATION_ERROR": {"PROJECT_ADMIN", "QA_MANAGER", "QA_ENGINEER", "AI_ENGINEER"},
    "REPORT_READY": None,
    "DEFECT_ASSIGNED": set(),  # 담당자 개인 알림으로만 보낸다
}


def notify_user(user_id: int, project_id: int | None, event_type: str, title: str, body: str = "",
                link: str | None = None, dedup_key: str | None = None) -> None:
    if dedup_key and db.one("SELECT id FROM notifications WHERE user_id = ? AND dedup_key = ?", [user_id, dedup_key]):
        return
    db.insert("notifications", {
        "user_id": user_id, "project_id": project_id, "event_type": event_type, "title": title[:200],
        "body": (body or "")[:2000], "link": link, "dedup_key": dedup_key, "created_at": db.utcnow(),
    })


def notify_project(project_id: int, event_type: str, title: str, body: str = "", link: str | None = None,
                   dedup_key: str | None = None) -> int:
    roles = EVENT_ROLES.get(event_type)
    members = db.query(
        "SELECT pm.user_id, r.code FROM project_members pm JOIN roles r ON r.id = pm.role_id "
        "JOIN users u ON u.id = pm.user_id WHERE pm.project_id = ? AND u.status = 'ACTIVE'",
        [project_id],
    )
    sent = 0
    for m in members:
        if roles is not None and m["code"] not in roles:
            continue
        notify_user(m["user_id"], project_id, event_type, title, body, link, dedup_key)
        sent += 1
    return sent
