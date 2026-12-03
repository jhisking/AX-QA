"""시스템 관리 API: 사용자·역할, LLM 게이트웨이, 감사 로그, 시스템 상태(IAM-002~007, 12.3)."""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from .. import __version__, db
from ..security import passwords, rbac
from ..services import audit, llm, users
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
    temp = password or passwords.generate_password()
    try:
        uid = users.create_user(username, display_name, temp, email, roles, must_change=True)
    except users.AuthError as exc:
        raise ApiError(400, exc.code, exc.message) from None
    audit.log("USER_CREATE", "user", uid, detail={"username": username, "platform_roles": roles})
    out = users.public_user(db.one("SELECT * FROM users WHERE id = ?", [uid]))
    if not password:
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
