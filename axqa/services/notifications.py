"""알림(명세 13장): 플랫폼 내 알림 + 이메일·Webhook 채널, 사용자별 구독, 중복 방지.

- 같은 dedup_key 알림은 사용자당 한 번만 만든다.
- 사용자 구독(notification_prefs): 이벤트별 플랫폼 내/이메일 수신 여부. 없으면 기본값(내 알림 ON, 이메일 OFF).
- 프로젝트 Webhook: 프로젝트 설정 webhook_url/webhook_events (channels.py).
"""
from __future__ import annotations

from .. import db
from . import channels

EVENT_TYPES: dict[str, str] = {
    "GATE_FAILED": "품질 게이트 실패",
    "JOB_FAILED": "작업·테스트·AI 평가 실패",
    "DEFECT_CRITICAL": "Critical 결함 등록",
    "DEFECT_ASSIGNED": "결함 배정",
    "SECURITY_FINDING": "신규 High 이상 보안 취약점",
    "INTEGRATION_ERROR": "도구 연결 실패",
    "REPORT_READY": "보고서 생성 완료",
}

# 이벤트 → 알림을 받을 프로젝트 역할(None 이면 모든 멤버, 빈 집합이면 개인 알림 전용)
EVENT_ROLES: dict[str, set[str] | None] = {
    "JOB_FAILED": None,
    "GATE_FAILED": None,
    "DEFECT_CRITICAL": None,
    "SECURITY_FINDING": {"PROJECT_ADMIN", "QA_MANAGER", "SECURITY_AUDITOR", "DEVELOPER"},
    "INTEGRATION_ERROR": {"PROJECT_ADMIN", "QA_MANAGER", "QA_ENGINEER", "AI_ENGINEER"},
    "REPORT_READY": None,
    "DEFECT_ASSIGNED": set(),
}


def prefs(user_id: int) -> dict[str, dict]:
    rows = {r["event_type"]: r for r in db.query("SELECT * FROM notification_prefs WHERE user_id = ?", [user_id])}
    return {e: {"event_type": e, "label": label, "in_app": bool(rows[e]["in_app"]) if e in rows else True,
                "email": bool(rows[e]["email"]) if e in rows else False} for e, label in EVENT_TYPES.items()}


def save_prefs(user_id: int, items: list[dict]) -> dict:
    for it in items:
        if it.get("event_type") not in EVENT_TYPES:
            continue
        db.execute("INSERT INTO notification_prefs (user_id, event_type, in_app, email) VALUES (?, ?, ?, ?) "
                   "ON CONFLICT(user_id, event_type) DO UPDATE SET in_app = excluded.in_app, email = excluded.email",
                   [user_id, it["event_type"], 1 if it.get("in_app", True) else 0, 1 if it.get("email") else 0])
    return prefs(user_id)


def notify_user(user_id: int, project_id: int | None, event_type: str, title: str, body: str = "",
                link: str | None = None, dedup_key: str | None = None) -> None:
    if dedup_key and db.one("SELECT id FROM notifications WHERE user_id = ? AND dedup_key = ?", [user_id, dedup_key]):
        return
    p = prefs(user_id).get(event_type, {"in_app": True, "email": False})
    # 플랫폼 내 알림은 구독을 꺼도 기록은 남기되 읽음 처리해 배지를 띄우지 않는다(감사·중복 방지 목적)
    db.insert("notifications", {
        "user_id": user_id, "project_id": project_id, "event_type": event_type, "title": title[:200],
        "body": (body or "")[:2000], "link": link, "dedup_key": dedup_key, "created_at": db.utcnow(),
        "read_at": None if p["in_app"] else db.utcnow(),
    })
    if p["email"]:
        email = db.scalar("SELECT email FROM users WHERE id = ? AND status = 'ACTIVE'", [user_id])
        if email:
            text = f"{title}\n\n{body or ''}\n\n" + (f"바로가기: {channels.public_url('/' + link)}\n" if link else "")
            channels.enqueue_email(email, f"[AX-QA] {title}", text + "\n— AX-QA Platform 알림(구독 설정에서 변경 가능)",
                                   project_id, event_type)


def notify_project(project_id: int, event_type: str, title: str, body: str = "", link: str | None = None,
                   dedup_key: str | None = None) -> int:
    roles = EVENT_ROLES.get(event_type)
    already = bool(dedup_key and db.one("SELECT id FROM notifications WHERE project_id = ? AND dedup_key = ?",
                                        [project_id, dedup_key]))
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
    if not already:
        channels.enqueue_webhook(project_id, event_type, title, body, link)  # 프로젝트 Webhook(설정된 경우)
    return sent
