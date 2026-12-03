"""인증·내 정보·알림 API (IAM-001, 005, 007)."""
from __future__ import annotations

import secrets

from flask import Blueprint, current_app, g, jsonify, session

from .. import __version__, db
from ..security import rbac
from ..services import audit, users
from .common import ApiError, Body, current_user

bp = Blueprint("auth", __name__)


def _me_payload(user: dict) -> dict:
    out = users.public_user(user)
    out["platform_permissions"] = sorted(rbac.platform_permissions(user["id"]))
    out["is_platform_admin"] = rbac.is_platform_admin(user["id"])
    out["csrf_token"] = session.get("csrf")
    pids = rbac.visible_project_ids(user["id"])
    if pids is None:
        projects = db.query("SELECT id, project_key, name FROM projects WHERE deleted_at IS NULL ORDER BY name")
    else:
        projects = db.query(
            f"SELECT id, project_key, name FROM projects WHERE deleted_at IS NULL AND id IN ({','.join('?' for _ in pids) or 'NULL'}) "
            "ORDER BY name", pids)
    for p in projects:
        p["role"] = rbac.project_role(user["id"], p["id"]) or ("PLATFORM_ADMIN" if out["is_platform_admin"] else None)
        p["permissions"] = sorted(rbac.project_permissions(user["id"], p["id"]))
    out["projects"] = projects
    out["version"] = __version__
    return out


@bp.get("/health")
def health():
    return jsonify({"status": "UP", "version": __version__})


@bp.get("/auth/session")
def session_state():
    """로그인 여부만 확인(화면 첫 진입 시 401 오류 없이 판단하기 위함)."""
    user = g.user
    return jsonify({"authenticated": bool(user), "must_change_password": bool(user and user["must_change_password"])})


@bp.post("/auth/login")
def login():
    b = Body()
    username = b.str("username", required=True, max_len=100)
    password = b.str("password", required=True, max_len=200)
    b.check()
    settings = current_app.extensions["axqa_settings"]
    try:
        user = users.authenticate(username, password, settings.login_max_failures, settings.login_lock_minutes)
    except users.AuthError as exc:
        raise ApiError(401 if exc.code == "INVALID_CREDENTIALS" else 403, exc.code, exc.message) from None
    session.clear()
    session.permanent = True
    session["uid"] = user["id"]
    session["pwv"] = user["password_changed_at"]
    session["csrf"] = secrets.token_urlsafe(32)
    g.user = user
    return jsonify(_me_payload(user))


@bp.post("/auth/logout")
def logout():
    user = current_user()
    audit.log("LOGOUT", "user", user["id"])
    session.clear()
    return jsonify({"ok": True})


@bp.get("/auth/me")
def me():
    return jsonify(_me_payload(current_user()))


@bp.post("/auth/change-password")
def change_password():
    user = current_user()
    b = Body()
    current = b.str("current_password", required=True, max_len=200)
    new = b.str("new_password", required=True, max_len=200)
    b.check()
    try:
        users.change_password(user["id"], current, new)
    except users.AuthError as exc:
        raise ApiError(400, exc.code, exc.message) from None
    audit.log("PASSWORD_CHANGE", "user", user["id"])
    row = db.one("SELECT * FROM users WHERE id = ?", [user["id"]])
    session["pwv"] = row["password_changed_at"]
    return jsonify(_me_payload(row))


# ---------- 알림 ----------
@bp.get("/notifications")
def list_notifications():
    user = current_user()
    items = db.query(
        "SELECT n.*, p.name AS project_name FROM notifications n LEFT JOIN projects p ON p.id = n.project_id "
        "WHERE n.user_id = ? ORDER BY n.id DESC LIMIT 100", [user["id"]])
    unread = db.scalar("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read_at IS NULL", [user["id"]])
    return jsonify({"items": items, "unread": unread})


@bp.post("/notifications/<int:nid>/read")
def read_notification(nid: int):
    user = current_user()
    db.execute("UPDATE notifications SET read_at = ? WHERE id = ? AND user_id = ?", [db.utcnow(), nid, user["id"]])
    return jsonify({"ok": True})


@bp.post("/notifications/read-all")
def read_all():
    user = current_user()
    db.execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL", [db.utcnow(), user["id"]])
    return jsonify({"ok": True})
