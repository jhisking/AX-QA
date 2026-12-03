"""프로젝트·멤버·환경 API (명세 4.2)."""
from __future__ import annotations

import re

from flask import Blueprint, jsonify

from .. import db
from ..security import rbac
from ..services import api_tokens, audit, templates
from .common import ApiError, Body, current_user, load_owned, require_platform, require_project

bp = Blueprint("projects", __name__)

PROJECT_TYPES = ["SI", "AX", "RAG", "AGENT", "DATA", "CLOUD", "OPERATION"]
PROJECT_STATUSES = ["PLANNED", "ACTIVE", "CLOSED"]
ENV_TYPES = ["DEV", "TEST", "STAGING", "PROD"]
PROJECT_ROLES = [r for r in rbac.ROLES if r != "PLATFORM_ADMIN"]


def _project_out(p: dict) -> dict:
    p = dict(p)
    if "settings_json" in p:
        p["settings"] = _public_settings(db.loads(p.pop("settings_json"), {}))
    return p


def _public_settings(settings: dict) -> dict:
    out = {k: v for k, v in settings.items() if k != "webhook_secret_ref"}
    out["has_webhook_secret"] = bool(settings.get("webhook_secret_ref"))
    return out


@bp.get("/projects")
def list_projects():
    user = current_user()
    pids = rbac.visible_project_ids(user["id"])
    sql = ("SELECT p.*, (SELECT COUNT(*) FROM project_members m WHERE m.project_id = p.id) AS member_count, "
           "(SELECT total_score FROM quality_snapshots s WHERE s.project_id = p.id AND s.environment_id IS NULL ORDER BY s.id DESC LIMIT 1) AS last_score, "
           "(SELECT gate_status FROM quality_snapshots s WHERE s.project_id = p.id AND s.environment_id IS NULL ORDER BY s.id DESC LIMIT 1) AS last_gate "
           "FROM projects p WHERE p.deleted_at IS NULL")
    params: list = []
    if pids is not None:
        sql += f" AND p.id IN ({','.join('?' for _ in pids) or 'NULL'})"
        params = pids
    return jsonify([_project_out(p) for p in db.query(sql + " ORDER BY p.status, p.name", params)])


def _read_project_body(b: Body, creating: bool) -> dict:
    data = {
        "name": b.str("name", required=creating, max_len=200),
        "customer_name": b.str("customer_name", max_len=200),
        "project_type": b.str("project_type", required=creating, choices=PROJECT_TYPES),
        "description": b.str("description", max_len=4000),
        "start_date": b.date("start_date"),
        "end_date": b.date("end_date"),
        "evidence_retention_days": b.int("evidence_retention_days", min_value=30, max_value=36500),
    }
    if creating:
        data["project_key"] = b.str("project_key", required=True, max_len=30)
    else:
        data["status"] = b.str("status", choices=PROJECT_STATUSES)
    return {k: v for k, v in data.items() if v is not None or (not creating and b.has(k))}


@bp.post("/projects")
def create_project():
    user = require_platform("project.create")
    b = Body()
    data = _read_project_body(b, creating=True)
    settings = b.obj("settings", {}) or {}
    template_code = b.str("template_code", max_len=50)
    copy_from = b.int("copy_from_project_id")
    b.check()
    if copy_from:
        require_project(copy_from, "project.read")  # 원본 접근 권한 확인
    if not re.match(r"^[A-Z0-9][A-Z0-9_-]{1,29}$", data["project_key"]):
        raise ApiError(400, "VALIDATION_FAILED", "프로젝트 코드는 영문 대문자·숫자·_- 2~30자입니다.")
    if db.one("SELECT id FROM projects WHERE project_key = ?", [data["project_key"]]):
        raise ApiError(409, "DUPLICATE", "이미 사용 중인 프로젝트 코드입니다.")
    if data.get("start_date") and data.get("end_date") and data["start_date"] > data["end_date"]:
        raise ApiError(400, "VALIDATION_FAILED", "종료일은 시작일 이후여야 합니다.")
    now = db.utcnow()
    with db.transaction():
        pid = db.insert("projects", {
            **data, "status": "ACTIVE",
            "settings_json": {"copilot_enabled": bool(settings.get("copilot_enabled")), "llm_external_allowed": False},
            "created_by": user["id"], "created_at": now, "updated_at": now,
        })
        db.insert("project_members", {"project_id": pid, "user_id": user["id"],
                                       "role_id": rbac.role_id("PROJECT_ADMIN"), "joined_at": now})
        audit.log("PROJECT_CREATE", "project", pid, pid, after=data)
        if copy_from:
            templates.copy_from(copy_from, pid, user["id"])
        else:
            try:
                templates.apply_template(pid, data["project_type"], template_code, user["id"])
            except ValueError as exc:
                raise ApiError(400, "VALIDATION_FAILED", str(exc)) from None
    return jsonify(_project_out(db.one("SELECT * FROM projects WHERE id = ?", [pid]))), 201


@bp.get("/projects/<int:pid>")
def get_project(pid: int):
    project = require_project(pid)
    project["settings"] = _public_settings(project["settings"])
    user = current_user()
    project["my_role"] = rbac.project_role(user["id"], pid) or "PLATFORM_ADMIN"
    project["my_permissions"] = sorted(rbac.project_permissions(user["id"], pid))
    project["environments"] = db.query("SELECT * FROM environments WHERE project_id = ? AND deleted_at IS NULL ORDER BY id", [pid])
    return jsonify(project)


@bp.put("/projects/<int:pid>")
def update_project(pid: int):
    before = require_project(pid, "project.update")
    b = Body()
    data = _read_project_body(b, creating=False)
    settings = b.obj("settings") if b.has("settings") else None
    b.check()
    if settings is not None:
        merged = {**before["settings"]}
        if "copilot_enabled" in settings:
            merged["copilot_enabled"] = bool(settings["copilot_enabled"])
        if "llm_external_allowed" in settings:
            if bool(settings["llm_external_allowed"]) and "policy.approve" not in rbac.project_permissions(current_user()["id"], pid):
                raise ApiError(403, "FORBIDDEN", "외부 LLM 전송 허용은 품질 정책 승인 권한이 필요합니다.")
            merged["llm_external_allowed"] = bool(settings["llm_external_allowed"])
        if "webhook_url" in settings:
            url = (settings.get("webhook_url") or "").strip()
            if url and not url.startswith(("http://", "https://")):
                raise ApiError(400, "VALIDATION_FAILED", "webhook_url 은 http(s) URL 이어야 합니다.")
            merged["webhook_url"] = url or None
        if "webhook_events" in settings:
            from ..services.notifications import EVENT_TYPES
            merged["webhook_events"] = [e for e in (settings.get("webhook_events") or []) if e in EVENT_TYPES]
        if settings.get("webhook_secret"):
            from ..security import crypto
            merged["webhook_secret_ref"] = crypto.put_secret(settings["webhook_secret"], merged.get("webhook_secret_ref"))
        if "legal_hold" in settings:
            if "policy.approve" not in rbac.project_permissions(current_user()["id"], pid):
                raise ApiError(403, "FORBIDDEN", "법적 보존(legal hold) 설정은 승인 권한이 필요합니다.")
            merged["legal_hold"] = bool(settings["legal_hold"])
        if "trace_masking" in settings:
            if not bool(settings["trace_masking"]) and "policy.approve" not in rbac.project_permissions(current_user()["id"], pid):
                raise ApiError(403, "FORBIDDEN", "트레이스 원문 저장(마스킹 해제)은 승인 권한이 필요합니다.")
            merged["trace_masking"] = bool(settings["trace_masking"])
        if "trace_retention_days" in settings:
            try:
                days = int(settings["trace_retention_days"])
            except (TypeError, ValueError):
                days = 0
            if not 1 <= days <= 3650:
                raise ApiError(400, "VALIDATION_FAILED", "trace_retention_days 는 1~3650 이어야 합니다.")
            merged["trace_retention_days"] = days
        data["settings_json"] = merged
    data["updated_at"] = db.utcnow()
    db.update("projects", pid, data)
    audit.log("PROJECT_UPDATE", "project", pid, pid, {"fields": sorted(data)}, before=before, after=data)
    return get_project(pid)


# ---------- 멤버 ----------
@bp.get("/projects/<int:pid>/members")
def list_members(pid: int):
    require_project(pid)
    return jsonify(db.query(
        "SELECT pm.id, pm.user_id, u.username, u.display_name, u.email, u.status, r.code AS role, r.name AS role_name, pm.joined_at "
        "FROM project_members pm JOIN users u ON u.id = pm.user_id JOIN roles r ON r.id = pm.role_id "
        "WHERE pm.project_id = ? ORDER BY r.id, u.display_name", [pid]))


@bp.post("/projects/<int:pid>/members")
def add_member(pid: int):
    require_project(pid, "member.manage")
    b = Body()
    user_id = b.int("user_id", required=True)
    role = b.str("role", required=True, choices=PROJECT_ROLES)
    b.check()
    if not db.one("SELECT id FROM users WHERE id = ? AND status = 'ACTIVE'", [user_id]):
        raise ApiError(404, "NOT_FOUND", "사용자를 찾을 수 없습니다.")
    existing = db.one("SELECT * FROM project_members WHERE project_id = ? AND user_id = ?", [pid, user_id])
    if existing:
        db.execute("UPDATE project_members SET role_id = ? WHERE id = ?", [rbac.role_id(role), existing["id"]])
        audit.log("MEMBER_ROLE_CHANGE", "project_member", user_id, pid, {"role": role})
    else:
        db.insert("project_members", {"project_id": pid, "user_id": user_id, "role_id": rbac.role_id(role),
                                       "joined_at": db.utcnow()})
        audit.log("MEMBER_ADD", "project_member", user_id, pid, {"role": role})
    return list_members(pid)


@bp.delete("/projects/<int:pid>/members/<int:user_id>")
def remove_member(pid: int, user_id: int):
    require_project(pid, "member.manage")
    admins = db.scalar("SELECT COUNT(*) FROM project_members pm JOIN roles r ON r.id = pm.role_id "
                       "WHERE pm.project_id = ? AND r.code = 'PROJECT_ADMIN'", [pid])
    target_role = rbac.project_role(user_id, pid)
    if target_role == "PROJECT_ADMIN" and admins <= 1:
        raise ApiError(400, "INVALID_OPERATION", "마지막 프로젝트 관리자는 제거할 수 없습니다.")
    db.execute("DELETE FROM project_members WHERE project_id = ? AND user_id = ?", [pid, user_id])
    audit.log("MEMBER_REMOVE", "project_member", user_id, pid, {"role": target_role})
    return list_members(pid)


# ---------- 환경 ----------
@bp.get("/projects/<int:pid>/environments")
def list_envs(pid: int):
    require_project(pid)
    return jsonify(db.query("SELECT * FROM environments WHERE project_id = ? AND deleted_at IS NULL ORDER BY id", [pid]))


def _env_body(b: Body, creating: bool) -> dict:
    data = {
        "name": b.str("name", required=creating, max_len=100),
        "base_url": b.str("base_url", max_len=500),
        "environment_type": b.str("environment_type", required=creating, choices=ENV_TYPES),
        "status": b.str("status", choices=["ACTIVE", "INACTIVE"]),
    }
    b.check()
    if data.get("base_url") and not data["base_url"].startswith(("http://", "https://")):
        raise ApiError(400, "VALIDATION_FAILED", "base_url 은 http(s) URL 이어야 합니다.")
    return {k: v for k, v in data.items() if v is not None or b.has(k)}


@bp.post("/projects/<int:pid>/environments")
def create_env(pid: int):
    require_project(pid, "project.update")
    data = _env_body(Body(), True)
    now = db.utcnow()
    eid = db.insert("environments", {**data, "project_id": pid, "status": data.get("status") or "ACTIVE",
                                      "created_at": now, "updated_at": now})
    audit.log("ENVIRONMENT_CREATE", "environment", eid, pid, after=data)
    return jsonify(db.one("SELECT * FROM environments WHERE id = ?", [eid])), 201


@bp.put("/environments/<int:eid>")
def update_env(eid: int):
    row = load_owned("environments", eid, "project.update")
    data = _env_body(Body(), False)
    data["updated_at"] = db.utcnow()
    db.update("environments", eid, data)
    audit.log("ENVIRONMENT_UPDATE", "environment", eid, row["project_id"], before=row, after=data)
    return jsonify(db.one("SELECT * FROM environments WHERE id = ?", [eid]))


@bp.delete("/environments/<int:eid>")
def delete_env(eid: int):
    row = load_owned("environments", eid, "project.update")
    db.update("environments", eid, {"deleted_at": db.utcnow()})
    audit.log("ENVIRONMENT_DELETE", "environment", eid, row["project_id"])
    return jsonify({"ok": True})


# ---------- CI/CD 연동 토큰 ----------
@bp.get("/projects/<int:pid>/api-tokens")
def list_tokens(pid: int):
    require_project(pid, "member.manage")
    rows = db.query("SELECT t.*, u.display_name AS created_by_name FROM api_tokens t JOIN users u ON u.id = t.created_by "
                    "WHERE t.project_id = ? ORDER BY t.id DESC", [pid])
    return jsonify([api_tokens.public(r) for r in rows])


@bp.post("/projects/<int:pid>/api-tokens")
def create_token(pid: int):
    """CI/CD(Jenkins·GitLab CI) 용 토큰 발급. 토큰 원문은 이 응답에서 한 번만 제공된다."""
    require_project(pid, "member.manage")
    b = Body()
    name = b.str("name", required=True, max_len=100)
    days = b.int("expires_days", min_value=1, max_value=730)
    b.check()
    tid, token = api_tokens.create(pid, name, current_user()["id"], days)
    out = api_tokens.public(db.one("SELECT * FROM api_tokens WHERE id = ?", [tid]))
    out["token"] = token
    return jsonify(out), 201


@bp.delete("/api-tokens/<int:tid>")
def revoke_token(tid: int):
    row = db.one("SELECT * FROM api_tokens WHERE id = ?", [tid])
    if not row:
        raise ApiError(404, "NOT_FOUND", "토큰을 찾을 수 없습니다.")
    require_project(row["project_id"], "member.manage")
    api_tokens.revoke(row)
    return jsonify({"ok": True})



@bp.get("/project-templates")
def project_templates():
    current_user()
    return jsonify(templates.describe())
