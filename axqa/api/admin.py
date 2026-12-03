"""시스템 관리 API: 사용자·역할, LLM 게이트웨이, 감사 로그, 시스템 상태(IAM-002~007, 12.3)."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from .. import __version__, db
from ..security import passwords, rbac
from ..services import audit, channels, ldap_auth, llm, maintenance, sysconfig, users
from .common import ApiError, Body, current_user, paginate, require_platform

bp = Blueprint("admin", __name__)


@bp.get("/roles")
def roles():
    current_user()
    return jsonify([
        {"code": code, "name": name, "description": desc, "permissions": rbac.ROLE_PERMISSIONS[code]}
        for code, (name, desc) in rbac.ROLES.items()
    ])


@bp.get("/users")
def list_users():
    require_platform("user.manage")
    rows = db.query("SELECT * FROM users ORDER BY id")
    return jsonify([users.public_user(r) for r in rows])


@bp.get("/users/lookup")
def lookup_users():
    """멤버 추가용 간단 검색(활성 사용자 id/이름만)."""
    current_user()
    q = f"%{request.args.get('q', '')[:50]}%"
    return jsonify(db.query(
        "SELECT id, username, display_name FROM users WHERE status = 'ACTIVE' AND (username LIKE ? OR display_name LIKE ?) "
        "ORDER BY username LIMIT 20", [q, q]))


@bp.post("/users")
def create_user():
    require_platform("user.manage")
    b = Body()
    username = b.str("username", required=True, max_len=50)
    display_name = b.str("display_name", required=True, max_len=100)
    email = b.str("email", max_len=200)
    roles = b.obj("platform_roles", []) or []
    password = b.str("password", max_len=200)
    b.check()
    import re
    if not re.match(r"^[A-Za-z0-9._-]{3,50}$", username):
        raise ApiError(400, "VALIDATION_FAILED", "사용자 ID 는 영문·숫자·._- 3~50자입니다.")
    send_invite = bool((request.get_json(silent=True) or {}).get("invite"))
    if send_invite and not email:
        raise ApiError(400, "VALIDATION_FAILED", "초대 메일을 보내려면 이메일이 필요합니다.")
    temp = password or passwords.generate_password()
    try:
        uid = users.create_user(username, display_name, temp, email, roles, must_change=True)
    except users.AuthError as exc:
        raise ApiError(400, exc.code, exc.message) from None
    audit.log("USER_CREATE", "user", uid, detail={"username": username, "platform_roles": roles, "invite": send_invite})
    out = users.public_user(db.one("SELECT * FROM users WHERE id = ?", [uid]))
    if send_invite:
        token = users.create_invite(uid, require_platform("user.manage")["id"])
        link = channels.public_url(f"/#/invite/{token}")
        queued = channels.enqueue_email(email, "[AX-QA] 계정 초대", f"{display_name}님, AX-QA Platform 계정({username})이 만들어졌습니다.\n\n"
                                        f"아래 링크에서 72시간 안에 비밀번호를 설정하세요.\n{link}\n")
        out["invite_sent"] = bool(queued)
        if not queued:
            out["invite_link"] = link  # SMTP 미설정 시 관리자가 직접 전달
    elif not password:
        out["temporary_password"] = temp  # 생성 응답에서 한 번만 보여준다
    return jsonify(out), 201


@bp.patch("/users/<int:uid>")
def update_user(uid: int):
    admin = require_platform("user.manage")
    row = db.one("SELECT * FROM users WHERE id = ?", [uid])
    if not row:
        raise ApiError(404, "NOT_FOUND", "사용자를 찾을 수 없습니다.")
    b = Body()
    values = {}
    if b.has("display_name"):
        values["display_name"] = b.str("display_name", required=True, max_len=100)
    if b.has("email"):
        values["email"] = b.str("email", max_len=200)
    if b.has("status"):
        values["status"] = b.str("status", required=True, choices=["ACTIVE", "DISABLED"])
        if uid == admin["id"] and values["status"] == "DISABLED":
            raise ApiError(400, "INVALID_OPERATION", "자기 자신을 비활성화할 수 없습니다.")
    roles = b.obj("platform_roles") if b.has("platform_roles") else None
    b.check()
    if roles is not None:
        if uid == admin["id"] and "PLATFORM_ADMIN" not in roles:
            raise ApiError(400, "INVALID_OPERATION", "자기 자신의 관리자 권한은 해제할 수 없습니다.")
        try:
            users.set_platform_roles(uid, roles)
        except users.AuthError as exc:
            raise ApiError(400, exc.code, exc.message) from None
        audit.log("USER_ROLE_CHANGE", "user", uid, detail={"platform_roles": roles},
                  before=rbac.platform_roles(uid), after=roles)
    if values:
        values["updated_at"] = db.utcnow()
        if values.get("status") == "DISABLED":
            values["password_changed_at"] = db.utcnow()  # 기존 세션 무효화
        db.update("users", uid, values)
        audit.log("USER_UPDATE", "user", uid, detail={k: v for k, v in values.items() if k != "password_changed_at"})
    return jsonify(users.public_user(db.one("SELECT * FROM users WHERE id = ?", [uid])))


@bp.post("/users/<int:uid>/reset-password")
def reset_password(uid: int):
    require_platform("user.manage")
    if not db.one("SELECT id FROM users WHERE id = ?", [uid]):
        raise ApiError(404, "NOT_FOUND", "사용자를 찾을 수 없습니다.")
    temp = passwords.generate_password()
    users.change_password(uid, None, temp, by_admin=True)
    audit.log("USER_PASSWORD_RESET", "user", uid)
    return jsonify({"temporary_password": temp})


@bp.post("/users/<int:uid>/unlock")
def unlock(uid: int):
    require_platform("user.manage")
    db.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = ?", [uid])
    audit.log("USER_UNLOCK", "user", uid)
    return jsonify({"ok": True})


# ---------- LLM Gateway ----------
@bp.get("/system/llm")
def get_llm():
    require_platform("system.manage")
    return jsonify(llm.public_config())


@bp.put("/system/llm")
def put_llm():
    user = require_platform("system.manage")
    b = Body()
    data = {}
    if b.has("enabled"):
        data["enabled"] = b.bool("enabled")
    if b.has("internal"):
        data["internal"] = b.bool("internal", True)
    for key in ("provider", "base_url", "model"):
        if b.has(key):
            data[key] = b.str(key, max_len=300) or ""
    if b.has("timeout_sec"):
        data["timeout_sec"] = b.int("timeout_sec", min_value=5, max_value=600)
    if b.has("temperature"):
        data["temperature"] = b.float("temperature")
    for key in ("cost_per_1k_input", "cost_per_1k_output"):
        if b.has(key):
            data[key] = max(0.0, b.float(key) or 0.0)
    if b.has("max_requests_per_minute"):
        data["max_requests_per_minute"] = b.int("max_requests_per_minute", min_value=0, max_value=10000)
    for key in ("fallback_model", "fallback_base_url"):
        if b.has(key):
            data[key] = b.str(key, max_len=300) or ""
    if b.has("api_key"):
        data["api_key"] = b.str("api_key", max_len=500)
    data["clear_api_key"] = b.bool("clear_api_key")
    b.check()
    try:
        cfg = llm.save_config(data, user["id"])
    except llm.LLMError as exc:
        raise ApiError(400, exc.code, exc.message) from None
    audit.log("LLM_GATEWAY_UPDATE", "system_settings", "llm_gateway",
              detail={k: v for k, v in data.items() if k != "api_key"})
    return jsonify(cfg)


@bp.post("/system/llm/test")
def test_llm():
    require_platform("system.manage")
    cfg = llm.get_config()
    if not cfg["model"]:
        raise ApiError(400, "NOT_CONFIGURED", "모델 이름을 먼저 설정하세요.")
    if not cfg["internal"] and not current_app.extensions["axqa_settings"].allow_external_llm:
        raise ApiError(400, "EXTERNAL_LLM_BLOCKED", "외부 LLM 전송이 서버 정책으로 차단되어 있습니다.")
    try:
        res = llm.chat(cfg, "Reply with the single word OK.", "ping")
    except llm.LLMError as exc:
        return jsonify({"ok": False, "message": exc.message})
    return jsonify({"ok": True, "message": f"응답 수신({res['latency_ms']}ms): {res['text'][:100]}", "model": res["model"]})


# ---------- 감사 로그(전체) ----------
@bp.get("/audit-logs")
def all_audit_logs():
    require_platform("audit.read_all")
    where, params = "WHERE 1=1", []
    for key in ("action", "resource_type"):
        if request.args.get(key):
            where += f" AND {key} = ?"
            params.append(request.args[key])
    if request.args.get("actor"):
        where += " AND actor_name LIKE ?"
        params.append(f"%{request.args['actor']}%")
    return jsonify(paginate(f"SELECT * FROM audit_logs {where}", params, {"id": "id"}, "id,desc"))


@bp.get("/audit-logs/verify")
def verify_audit():
    require_platform("audit.read_all")
    result = audit.verify_chain()
    audit.log("AUDIT_VERIFY", "audit_logs", None, detail=result)
    return jsonify(result)


@bp.get("/system/status")
def system_status():
    require_platform("system.manage")
    settings = current_app.extensions["axqa_settings"]
    jobs = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status")}
    import shutil
    disk = shutil.disk_usage(settings.data_dir)
    return jsonify({
        "version": __version__, "db_path": str(settings.db_path),
        "db_size_mb": round(settings.db_path.stat().st_size / 1048576, 2) if settings.db_path.exists() else 0,
        "disk_free_gb": round(disk.free / 1073741824, 2), "jobs": jobs,
        "worker": "embedded" if current_app.extensions.get("axqa_worker") else "external",
        "runner_allowed_roots": [str(r) for r in settings.runner_allowed_roots],
        "runner_allowed_executables": settings.runner_allowed_executables,
        "allow_external_llm": settings.allow_external_llm,
        "users": db.scalar("SELECT COUNT(*) FROM users"), "projects": db.scalar("SELECT COUNT(*) FROM projects WHERE deleted_at IS NULL"),
    })


@bp.post("/users/<int:uid>/reset-mfa")
def reset_mfa(uid: int):
    require_platform("user.manage")
    if not db.one("SELECT id FROM users WHERE id = ?", [uid]):
        raise ApiError(404, "NOT_FOUND", "사용자를 찾을 수 없습니다.")
    users.mfa_disable(uid, by_admin=True)
    return jsonify({"ok": True})


@bp.post("/users/<int:uid>/invite")
def resend_invite(uid: int):
    admin = require_platform("user.manage")
    row = db.one("SELECT * FROM users WHERE id = ?", [uid])
    if not row or not row["email"]:
        raise ApiError(400, "VALIDATION_FAILED", "이메일이 등록된 사용자만 초대할 수 있습니다.")
    token = users.create_invite(uid, admin["id"])
    link = channels.public_url(f"/#/invite/{token}")
    queued = channels.enqueue_email(row["email"], "[AX-QA] 계정 초대(재발송)", f"아래 링크에서 72시간 안에 비밀번호를 설정하세요.\n{link}\n")
    return jsonify({"invite_sent": bool(queued), **({} if queued else {"invite_link": link})})


# ---------- 보안 정책 ----------
@bp.get("/system/security")
def get_security():
    require_platform("system.manage")
    from .auth import security_settings
    return jsonify(security_settings())


@bp.put("/system/security")
def put_security():
    user = require_platform("system.manage")
    from .auth import security_settings
    b = Body()
    cfg = security_settings()
    if b.has("mfa_required_for_admins"):
        cfg["mfa_required_for_admins"] = b.bool("mfa_required_for_admins")
    for key in ("rate_limit_per_min", "login_rate_limit_per_min"):
        if b.has(key):
            cfg[key] = b.int(key, min_value=0, max_value=100000)
    b.check()
    if cfg["mfa_required_for_admins"] and not user.get("mfa_enabled"):
        raise ApiError(400, "MFA_REQUIRED", "본인 계정에 2단계 인증을 먼저 설정한 뒤 관리자 MFA 필수를 켜세요.")
    sysconfig.put("security", cfg, user["id"])
    audit.log("SECURITY_POLICY_UPDATE", "system_settings", "security", detail=cfg)
    return jsonify(cfg)


# ---------- 알림 채널(SMTP) ----------
@bp.get("/system/smtp")
def get_smtp():
    require_platform("system.manage")
    return jsonify(channels.smtp_public())


@bp.put("/system/smtp")
def put_smtp():
    user = require_platform("system.manage")
    data = request.get_json(silent=True) or {}
    try:
        cfg = channels.save_smtp({k: data.get(k) for k in ("enabled", "host", "port", "security", "username", "from_addr",
                                                          "public_base_url", "password")}, user["id"])
    except ValueError as exc:
        raise ApiError(400, "VALIDATION_FAILED", str(exc)) from None
    audit.log("SMTP_UPDATE", "system_settings", "smtp", detail={k: v for k, v in cfg.items()})
    return jsonify(cfg)


@bp.post("/system/smtp/test")
def test_smtp():
    user = require_platform("system.manage")
    to = (request.get_json(silent=True) or {}).get("to") or user.get("email")
    if not to:
        raise ApiError(400, "VALIDATION_FAILED", "받는 주소(to)가 필요합니다.")
    try:
        channels.send_email(channels.smtp_config(), to, "[AX-QA] 메일 발송 테스트", "AX-QA Platform 메일 설정이 정상입니다.")
    except Exception as exc:
        return jsonify({"ok": False, "message": f"{exc.__class__.__name__}: {exc}"[:300]})
    return jsonify({"ok": True, "message": f"{to} 로 발송했습니다."})


@bp.get("/system/outbox")
def outbox():
    require_platform("system.manage")
    return jsonify(db.query("SELECT id, channel, target, event_type, subject, status, attempts, last_error, created_at, sent_at "
                            "FROM notification_outbox ORDER BY id DESC LIMIT 200"))


# ---------- LDAP ----------
@bp.get("/system/ldap")
def get_ldap():
    require_platform("system.manage")
    return jsonify(ldap_auth.public_config())


@bp.put("/system/ldap")
def put_ldap():
    user = require_platform("system.manage")
    data = request.get_json(silent=True) or {}
    roles = data.get("default_platform_roles")
    if roles is not None and (not isinstance(roles, list) or "PLATFORM_ADMIN" in roles):
        raise ApiError(400, "VALIDATION_FAILED", "기본 역할에 PLATFORM_ADMIN 은 지정할 수 없습니다.")
    try:
        cfg = ldap_auth.save(data, user["id"])
    except ldap_auth.LdapError as exc:
        raise ApiError(400, "VALIDATION_FAILED", str(exc)) from None
    audit.log("LDAP_UPDATE", "system_settings", "ldap", detail=cfg)
    return jsonify(cfg)


@bp.post("/system/ldap/test")
def test_ldap():
    require_platform("system.manage")
    try:
        return jsonify({"ok": True, "message": ldap_auth.test_connection(ldap_auth.config())})
    except ldap_auth.LdapError as exc:
        return jsonify({"ok": False, "message": str(exc)})


# ---------- 유지보수(보존 기간 파기 등) ----------
@bp.post("/system/maintenance/run")
def run_maintenance():
    require_platform("system.manage")
    result = maintenance.run(force=True)
    return jsonify(result)


@bp.get("/system/llm/usage")
def llm_usage():
    require_platform("system.manage")
    return jsonify(db.query(
        "SELECT substr(created_at, 1, 7) AS month, model, COUNT(*) AS calls, SUM(ok) AS ok_calls, SUM(fallback) AS fallback_calls, "
        "SUM(COALESCE(tokens_in,0)) AS tokens_in, SUM(COALESCE(tokens_out,0)) AS tokens_out, ROUND(SUM(COALESCE(cost,0)), 4) AS cost "
        "FROM llm_usage GROUP BY month, model ORDER BY month DESC, calls DESC LIMIT 100"))
