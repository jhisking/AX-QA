"""인증·내 정보·알림 API (IAM-001, 005, 007)."""
from __future__ import annotations

import secrets

from flask import Blueprint, current_app, g, jsonify, session

from .. import __version__, db
from ..security import rbac
from ..security import ratelimit, totp
from ..services import audit, channels, notifications, sysconfig, users
from .common import ApiError, Body, current_user

bp = Blueprint("auth", __name__)


def _me_payload(user: dict) -> dict:
    out = users.public_user(user)
    out["platform_permissions"] = sorted(rbac.platform_permissions(user["id"]))
    out["is_platform_admin"] = rbac.is_platform_admin(user["id"])
    out["csrf_token"] = session.get("csrf")
    out["must_setup_mfa"] = mfa_setup_required(user)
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


SECURITY_DEFAULT = {"mfa_required_for_admins": False, "rate_limit_per_min": 600, "login_rate_limit_per_min": 20}


def security_settings() -> dict:
    return sysconfig.get("security", dict(SECURITY_DEFAULT))


def mfa_setup_required(user: dict) -> bool:
    return bool(security_settings()["mfa_required_for_admins"] and not user.get("mfa_enabled")
                and user.get("auth_source", "LOCAL") == "LOCAL" and rbac.is_platform_admin(user["id"]))


def _start_session(user: dict) -> None:
    session.clear()
    session.permanent = True
    session["uid"] = user["id"]
    session["pwv"] = user["password_changed_at"]
    session["csrf"] = secrets.token_urlsafe(32)
    g.user = user


@bp.post("/auth/login")
def login():
    b = Body()
    username = b.str("username", required=True, max_len=100)
    password = b.str("password", required=True, max_len=200)
    b.check()
    settings = current_app.extensions["axqa_settings"]
    from flask import request
    wait = ratelimit.hit(f"login:{request.remote_addr}", int(security_settings()["login_rate_limit_per_min"]))
    if wait:
        raise ApiError(429, "TOO_MANY_REQUESTS", f"로그인 시도가 너무 많습니다. {wait}초 후 다시 시도하세요.")
    try:
        user = users.authenticate(username, password, settings.login_max_failures, settings.login_lock_minutes)
    except users.AuthError as exc:
        raise ApiError(401 if exc.code == "INVALID_CREDENTIALS" else 403, exc.code, exc.message) from None
    if user["mfa_enabled"]:
        # 2단계 인증 대기: 세션은 아직 로그인 상태가 아니다(5분 유효)
        session.clear()
        session["mfa_uid"] = user["id"]
        session["mfa_at"] = db.utcnow()
        return jsonify({"mfa_required": True})
    user = users.complete_login(user)
    _start_session(user)
    return jsonify(_me_payload(user))


@bp.post("/auth/mfa/verify")
def mfa_verify():
    b = Body()
    code = b.str("code", required=True, max_len=10)
    b.check()
    uid = session.get("mfa_uid")
    from datetime import datetime, timedelta, timezone
    started = session.get("mfa_at")
    if not uid or not started or datetime.fromisoformat(started.replace("Z", "+00:00")) < datetime.now(timezone.utc) - timedelta(minutes=5):
        session.clear()
        raise ApiError(401, "MFA_EXPIRED", "인증 시간이 지났습니다. 다시 로그인하세요.")
    wait = ratelimit.hit(f"mfa:{uid}", 10)
    if wait:
        raise ApiError(429, "TOO_MANY_REQUESTS", f"시도가 너무 많습니다. {wait}초 후 다시 시도하세요.")
    row = db.one("SELECT * FROM users WHERE id = ?", [uid])
    if not row or row["status"] != "ACTIVE" or not users.mfa_verify(row, code):
        audit.log("LOGIN_MFA", "user", uid, result="FAILED", actor={"id": uid, "username": row["username"] if row else None})
        raise ApiError(401, "INVALID_MFA_CODE", "인증 코드가 올바르지 않습니다.")
    row = users.complete_login(db.one("SELECT * FROM users WHERE id = ?", [uid]))
    _start_session(row)
    return jsonify(_me_payload(row))


@bp.post("/auth/mfa/setup")
def mfa_setup():
    """OTP 앱 등록용 비밀키 발급(확인 전까지 세션에만 보관)."""
    user = current_user()
    if user.get("auth_source") == "LDAP":
        raise ApiError(400, "LDAP_USER", "LDAP 계정은 디렉터리 정책을 따릅니다.")
    secret = totp.new_secret()
    session["mfa_pending"] = secret
    return jsonify({"secret": secret, "otpauth_uri": totp.provisioning_uri(secret, user["username"])})


@bp.post("/auth/mfa/enable")
def mfa_enable():
    user = current_user()
    b = Body()
    code = b.str("code", required=True, max_len=10)
    b.check()
    secret = session.get("mfa_pending")
    if not secret or not users.mfa_enable(user["id"], secret, code):
        raise ApiError(400, "INVALID_MFA_CODE", "인증 코드가 올바르지 않습니다. OTP 앱의 현재 코드를 입력하세요.")
    session.pop("mfa_pending", None)
    return jsonify(_me_payload(db.one("SELECT * FROM users WHERE id = ?", [user["id"]])))


@bp.post("/auth/mfa/disable")
def mfa_disable():
    user = current_user()
    b = Body()
    code = b.str("code", required=True, max_len=10)
    b.check()
    if mfa_setup_required({**user, "mfa_enabled": False}):
        raise ApiError(400, "MFA_REQUIRED", "관리자 계정은 2단계 인증이 필수입니다.")
    if not users.mfa_verify(user, code):
        raise ApiError(400, "INVALID_MFA_CODE", "인증 코드가 올바르지 않습니다.")
    users.mfa_disable(user["id"])
    return jsonify(_me_payload(db.one("SELECT * FROM users WHERE id = ?", [user["id"]])))


@bp.post("/auth/accept-invite")
def accept_invite():
    """초대 메일 링크로 비밀번호를 설정한다(로그인 불필요)."""
    b = Body()
    token = b.str("token", required=True, max_len=200)
    password = b.str("new_password", required=True, max_len=200)
    b.check()
    from flask import request
    if ratelimit.hit(f"invite:{request.remote_addr}", 20):
        raise ApiError(429, "TOO_MANY_REQUESTS", "시도가 너무 많습니다. 잠시 후 다시 시도하세요.")
    try:
        row = users.accept_invite(token, password)
    except users.AuthError as exc:
        raise ApiError(400, exc.code, exc.message) from None
    _start_session(row)
    return jsonify(_me_payload(row))


# ---------- 알림 구독 ----------
@bp.get("/auth/notification-prefs")
def get_prefs():
    user = current_user()
    return jsonify({"items": list(notifications.prefs(user["id"]).values()),
                    "email": user.get("email"), "email_channel_enabled": bool(channels.smtp_config()["enabled"])})


@bp.put("/auth/notification-prefs")
def put_prefs():
    user = current_user()
    b = Body()
    items = b.obj("items", []) or []
    b.check()
    notifications.save_prefs(user["id"], [i for i in items if isinstance(i, dict)])
    audit.log("NOTIFICATION_PREFS", "user", user["id"])
    return get_prefs()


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
