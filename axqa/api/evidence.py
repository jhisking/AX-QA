"""증적·감사 이력 API (명세 4.9)."""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, jsonify, request, send_file

from .. import db
from ..services import audit, evidence
from .common import ApiError, current_user, has_perm, load_owned, paginate, require_project

bp = Blueprint("evidence", __name__)

ENTITY_TABLES = {"PROJECT": None, "TEST_RUN": "test_runs", "DEFECT": "defects", "JOB": "jobs",
                 "AI_EVALUATION": "ai_evaluations", "REPORT": "reports"}


@bp.get("/projects/<int:pid>/evidence")
def list_evidence(pid: int):
    require_project(pid)
    where, params = "WHERE e.project_id = ? AND e.deleted_at IS NULL", [pid]
    for key in ("entity_type", "classification"):
        if request.args.get(key):
            where += f" AND e.{key} = ?"
            params.append(request.args[key])
    if request.args.get("entity_id"):
        where += " AND e.entity_id = ?"
        params.append(request.args["entity_id"])
    if request.args.get("raw") in ("0", "1"):
        where += " AND e.is_raw = ?"
        params.append(int(request.args["raw"]))
    return jsonify(paginate(
        "SELECT e.id, e.entity_type, e.entity_id, e.file_name, e.mime_type, e.file_size, e.sha256, e.classification, "
        "e.is_raw, e.pii_detected, e.description, e.retention_until, e.created_at, u.display_name AS uploaded_by_name "
        f"FROM evidence e LEFT JOIN users u ON u.id = e.uploaded_by {where}", params,
        {"id": "e.id", "file_name": "e.file_name"}, "id,desc"))


@bp.post("/projects/<int:pid>/evidence")
def upload_evidence(pid: int):
    require_project(pid, "evidence.upload")
    user = current_user()
    f = request.files.get("file")
    if not f or not f.filename:
        raise ApiError(400, "VALIDATION_FAILED", "파일을 선택하세요.")
    entity_type = request.form.get("entity_type", "PROJECT")
    if entity_type not in ENTITY_TABLES:
        raise ApiError(400, "VALIDATION_FAILED", f"entity_type 허용 값: {', '.join(ENTITY_TABLES)}")
    entity_id = request.form.get("entity_id")
    entity_id = int(entity_id) if entity_id and entity_id.isdigit() else None
    table = ENTITY_TABLES[entity_type]
    if table and (not entity_id or not db.one(f"SELECT id FROM {table} WHERE id = ? AND project_id = ?", [entity_id, pid])):
        raise ApiError(400, "VALIDATION_FAILED", "연결 대상이 프로젝트에 없습니다.")
    classification = request.form.get("classification", "INTERNAL")
    if classification not in evidence.CLASSIFICATIONS:
        raise ApiError(400, "VALIDATION_FAILED", "classification 값이 올바르지 않습니다.")
    tmp = evidence.tmp_path()
    f.save(tmp)
    try:
        eid = evidence.store(pid, entity_type, entity_id, Path(f.filename).name, tmp, user["id"],
                             classification=classification, description=(request.form.get("description") or "")[:1000] or None)
    finally:
        tmp.unlink(missing_ok=True)
    return jsonify(db.one("SELECT * FROM evidence WHERE id = ?", [eid])), 201


def _evidence(eid: int, perm: str) -> dict:
    row = db.one("SELECT * FROM evidence WHERE id = ? AND deleted_at IS NULL", [eid])
    if not row:
        raise ApiError(404, "NOT_FOUND", "증적을 찾을 수 없습니다.")
    require_project(row["project_id"], perm)
    return row


@bp.get("/evidence/<int:eid>/download")
def download(eid: int):
    row = _evidence(eid, "evidence.download")
    if row["classification"] == "SENSITIVE" and not has_perm("evidence.download_sensitive"):
        audit.log("EVIDENCE_DOWNLOAD", "evidence", eid, row["project_id"], {"denied": "sensitive"}, result="FAILED")
        raise ApiError(403, "FORBIDDEN", "민감 등급 증적은 별도 권한(evidence.download_sensitive)이 필요합니다.")
    audit.log("EVIDENCE_DOWNLOAD", "evidence", eid, row["project_id"], {"file": row["file_name"], "sha256": row["sha256"]})
    return send_file(evidence.storage().path(row["storage_key"]), mimetype=row["mime_type"], as_attachment=True,
                     download_name=row["file_name"])


@bp.get("/evidence/<int:eid>/verify")
def verify(eid: int):
    row = _evidence(eid, "project.read")
    ok = evidence.verify(row)
    audit.log("EVIDENCE_VERIFY", "evidence", eid, row["project_id"], {"valid": ok})
    return jsonify({"id": eid, "sha256": row["sha256"], "valid": ok})


@bp.delete("/evidence/<int:eid>")
def delete(eid: int):
    row = _evidence(eid, "evidence.delete")
    if row["is_raw"]:
        raise ApiError(400, "INVALID_OPERATION", "도구 원본 결과 증적은 보존 정책에 따라 삭제할 수 없습니다.")
    db.update("evidence", eid, {"deleted_at": db.utcnow()})
    audit.log("EVIDENCE_DELETE", "evidence", eid, row["project_id"], {"file": row["file_name"]})
    return jsonify({"ok": True})


@bp.get("/projects/<int:pid>/audit-logs")
def project_audit(pid: int):
    require_project(pid, "audit.read")
    where, params = "WHERE project_id = ?", [pid]
    if request.args.get("action"):
        where += " AND action = ?"
        params.append(request.args["action"])
    return jsonify(paginate(
        f"SELECT id, created_at, actor_name, action, resource_type, resource_id, result, detail_json, correlation_id "
        f"FROM audit_logs {where}", params, {"id": "id"}, "id,desc"))
