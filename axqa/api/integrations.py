"""도구 연계·실행·결과 가져오기·작업(Job) API (명세 4.5, 4.6, 9.2)."""
from __future__ import annotations

import hashlib
import hmac
from pathlib import Path

from flask import Blueprint, current_app, g, jsonify, request

from .. import db
from ..integrations import registry
from ..integrations.base import COLLECT, IMPORT, RUN
from ..services import audit, evidence, integrations, jobs
from .common import ApiError, Body, arg_int, current_user, load_owned, paginate, require_project

bp = Blueprint("integrations", __name__)


def _settings():
    return current_app.extensions["axqa_settings"]


@bp.get("/integration-types")
def integration_types():
    current_user()
    return jsonify(registry.describe_all())


@bp.get("/projects/<int:pid>/integrations")
def list_integrations(pid: int):
    require_project(pid, "integration.read")
    rows = db.query("SELECT * FROM tool_integrations WHERE project_id = ? AND deleted_at IS NULL ORDER BY id", [pid])
    out = []
    for r in rows:
        item = integrations.public(r)
        item["last_job"] = db.one("SELECT id, job_type, status, completed_at, error_message FROM jobs "
                                  "WHERE tool_integration_id = ? ORDER BY id DESC LIMIT 1", [r["id"]])
        item["job_count"] = db.scalar("SELECT COUNT(*) FROM jobs WHERE tool_integration_id = ?", [r["id"]])
        out.append(item)
    return jsonify(out)


def _integration_body(b: Body, creating: bool, pid: int) -> dict:
    data = {}
    if creating:
        data["tool_type"] = b.str("tool_type", required=True, choices=list(registry.ADAPTERS))
    for key, max_len in (("display_name", 100), ("endpoint", 500), ("license_note", 1000)):
        if b.has(key) or creating:
            data[key] = b.str(key, max_len=max_len)
    if b.has("config"):
        data["config"] = b.obj("config", {}) or {}
    if b.has("environment_id"):
        data["environment_id"] = b.int("environment_id")
    if b.has("secret"):
        data["secret"] = b.str("secret", max_len=4000)
    data["clear_secret"] = b.bool("clear_secret")
    b.check()
    if data.get("endpoint") and not data["endpoint"].startswith(("http://", "https://")):
        raise ApiError(400, "VALIDATION_FAILED", "endpoint 는 http(s) URL 이어야 합니다.")
    if data.get("environment_id") and not db.one(
            "SELECT id FROM environments WHERE id = ? AND project_id = ? AND deleted_at IS NULL", [data["environment_id"], pid]):
        raise ApiError(400, "VALIDATION_FAILED", "프로젝트의 환경이 아닙니다.")
    return data


@bp.post("/projects/<int:pid>/integrations")
def create_integration(pid: int):
    user = require_project(pid, "integration.manage") and current_user()
    data = _integration_body(Body(), True, pid)
    try:
        iid = integrations.create(pid, data, user["id"])
    except integrations.IntegrationError as exc:
        raise ApiError(400, exc.code, exc.message) from None
    return jsonify(integrations.public(db.one("SELECT * FROM tool_integrations WHERE id = ?", [iid]))), 201


@bp.get("/integrations/<int:iid>")
def get_integration(iid: int):
    row = load_owned("tool_integrations", iid, "integration.read")
    out = integrations.public(row)
    out["adapter"] = registry.get(row["tool_type"]).describe()
    return jsonify(out)


@bp.put("/integrations/<int:iid>")
def update_integration(iid: int):
    row = load_owned("tool_integrations", iid, "integration.manage")
    data = _integration_body(Body(), False, row["project_id"])
    integrations.update(row, data)
    return get_integration(iid)


@bp.post("/integrations/<int:iid>/disable")
def disable_integration(iid: int):
    row = load_owned("tool_integrations", iid, "integration.manage")
    integrations.set_enabled(row, False)
    return get_integration(iid)


@bp.post("/integrations/<int:iid>/enable")
def enable_integration(iid: int):
    row = load_owned("tool_integrations", iid, "integration.manage")
    integrations.set_enabled(row, True)
    return get_integration(iid)


@bp.delete("/integrations/<int:iid>")
def delete_integration(iid: int):
    row = load_owned("tool_integrations", iid, "integration.manage")
    db.update("tool_integrations", iid, {"deleted_at": db.utcnow(), "enabled": False, "connection_status": "DISABLED"})
    audit.log("INTEGRATION_DELETE", "tool_integration", iid, row["project_id"])
    return jsonify({"ok": True})


@bp.post("/integrations/<int:iid>/test-connection")
def test_connection(iid: int):
    row = load_owned("tool_integrations", iid, "integration.manage")
    result = integrations.test_connection(_settings(), row)
    return jsonify(result)


def _job_params(b: Body, pid: int) -> dict:
    payload = {}
    for key in ("suite_id", "dataset_id"):
        if b.has(key):
            payload[key] = b.int(key)
    for key in ("commit_sha", "model_name", "model_provider", "model_version", "prompt_version"):
        if b.has(key):
            payload[key] = b.str(key, max_len=200)
    if payload.get("suite_id") and not db.one("SELECT id FROM test_suites WHERE id = ? AND project_id = ?", [payload["suite_id"], pid]):
        raise ApiError(400, "VALIDATION_FAILED", "프로젝트의 테스트 스위트가 아닙니다.")
    if payload.get("dataset_id") and not db.one("SELECT id FROM ai_datasets WHERE id = ? AND project_id = ?", [payload["dataset_id"], pid]):
        raise ApiError(400, "VALIDATION_FAILED", "프로젝트의 평가 데이터셋이 아닙니다.")
    return payload


def _required_perm(row: dict) -> str:
    adapter = registry.get(row["tool_type"])
    return "ai.execute" if adapter.result_kind == "AI" else "test.execute"


def submit_tool_job(row: dict, job_type: str, b: Body, extra_payload: dict | None = None) -> dict:
    user = current_user()
    environment_id = b.int("environment_id")
    idem = b.str("idempotency_key", max_len=100)
    max_retries = b.int("max_retries", default=0, min_value=0, max_value=5)
    timeout = b.int("timeout_sec", min_value=10, max_value=86400)
    payload = {**_job_params(b, row["project_id"]), **(extra_payload or {})}
    b.check()
    if environment_id and not db.one("SELECT id FROM environments WHERE id = ? AND project_id = ?", [environment_id, row["project_id"]]):
        raise ApiError(400, "VALIDATION_FAILED", "프로젝트의 환경이 아닙니다.")
    if environment_id:
        payload["environment_id"] = environment_id
    try:
        job = jobs.submit(row["project_id"], job_type, user["id"], integration=row, payload=payload,
                          idempotency_key=idem, max_retries=max_retries, timeout_sec=timeout,
                          environment_id=environment_id, correlation_id=g.correlation_id, settings=_settings())
    except jobs.JobError as exc:
        raise ApiError(400, exc.code, exc.message) from None
    return jobs.public(job)


@bp.post("/integrations/<int:iid>/run")
def run_integration(iid: int):
    row = load_owned("tool_integrations", iid, "integration.read")
    require_project(row["project_id"], _required_perm(row))
    if RUN not in registry.get(row["tool_type"]).capabilities:
        raise ApiError(400, "UNSUPPORTED", "이 도구는 실행을 지원하지 않습니다.")
    return jsonify(submit_tool_job(row, "TOOL_RUN", Body())), 202


@bp.post("/integrations/<int:iid>/collect")
def collect_integration(iid: int):
    row = load_owned("tool_integrations", iid, "integration.read")
    require_project(row["project_id"], _required_perm(row))
    if COLLECT not in registry.get(row["tool_type"]).capabilities:
        raise ApiError(400, "UNSUPPORTED", "이 도구는 API 수집을 지원하지 않습니다.")
    return jsonify(submit_tool_job(row, "TOOL_COLLECT", Body())), 202


@bp.post("/integrations/<int:iid>/import")
def import_result(iid: int):
    """결과 파일 업로드(multipart: files[], 그 외 필드는 form)."""
    row = load_owned("tool_integrations", iid, "integration.read")
    require_project(row["project_id"], _required_perm(row))
    user = current_user()
    adapter = registry.get(row["tool_type"])
    if IMPORT not in adapter.capabilities:
        raise ApiError(400, "UNSUPPORTED", "이 도구는 결과 파일 가져오기를 지원하지 않습니다.")
    files = request.files.getlist("files")
    if not files or not files[0].filename:
        raise ApiError(400, "VALIDATION_FAILED", "결과 파일을 선택하세요.")
    ids = []
    for f in files:
        name = Path(f.filename).name
        if not name.lower().endswith(adapter.import_extensions):
            raise ApiError(400, "VALIDATION_FAILED", f"{name}: 허용 확장자 {', '.join(adapter.import_extensions)}")
        tmp = evidence.tmp_path()
        f.save(tmp)
        try:
            ids.append(evidence.store(row["project_id"], "JOB", None, name, tmp, user["id"],
                                      classification="CONFIDENTIAL", is_raw=True, description=f"{adapter.display_name} 결과 업로드"))
        finally:
            tmp.unlink(missing_ok=True)
    form = {k: v for k, v in request.form.items() if v != ""}
    job = submit_tool_job(row, "RESULT_IMPORT", Body(form), {"evidence_ids": ids})
    for eid in ids:
        db.execute("UPDATE evidence SET entity_id = ? WHERE id = ?", [job["id"], eid])
    return jsonify(job), 202


# ---------- SonarQube Webhook ----------
@bp.post("/webhooks/sonarqube/<int:iid>")
def sonar_webhook(iid: int):
    row = db.one("SELECT * FROM tool_integrations WHERE id = ? AND deleted_at IS NULL AND tool_type = 'SONARQUBE'", [iid])
    if not row:
        raise ApiError(404, "NOT_FOUND", "연계를 찾을 수 없습니다.")
    config = db.loads(row["config_json"], {})
    secret = config.get("webhook_secret")
    if not secret:
        raise ApiError(403, "WEBHOOK_DISABLED", "Webhook 비밀값이 설정되지 않은 연계입니다.")
    signature = request.headers.get("X-Sonar-Webhook-HMAC-SHA256", "")
    expected = hmac.new(secret.encode(), request.get_data(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        audit.log("WEBHOOK_REJECTED", "tool_integration", iid, row["project_id"], result="FAILED")
        raise ApiError(403, "INVALID_SIGNATURE", "Webhook 서명이 올바르지 않습니다.")
    payload = request.get_json(silent=True) or {}
    job = jobs.submit(row["project_id"], "TOOL_COLLECT", None, integration=row,
                      payload={"webhook": True, "analysis_id": payload.get("taskId"),
                               "commit_sha": payload.get("revision")},
                      idempotency_key=f"sonar-webhook:{payload.get('taskId')}" if payload.get("taskId") else None,
                      settings=_settings())
    return jsonify({"job_id": job["id"], "status": job["status"]}), 202


# ---------- 작업(Job) ----------
@bp.get("/jobs")
def list_jobs():
    pid = arg_int("project_id")
    if pid is None:
        raise ApiError(400, "VALIDATION_FAILED", "project_id 가 필요합니다.")
    require_project(pid)
    where, params = "WHERE j.project_id = ?", [pid]
    if request.args.get("status"):
        where += " AND j.status = ?"
        params.append(request.args["status"])
    if request.args.get("job_type"):
        where += " AND j.job_type = ?"
        params.append(request.args["job_type"])
    page = paginate(
        "SELECT j.id, j.job_type, j.status, j.tool_integration_id, t.display_name AS integration_name, t.tool_type, "
        "j.created_at, j.started_at, j.completed_at, j.error_message, j.retry_count, j.max_retries, u.display_name AS created_by_name "
        f"FROM jobs j LEFT JOIN tool_integrations t ON t.id = j.tool_integration_id LEFT JOIN users u ON u.id = j.created_by {where}",
        params, {"id": "j.id", "status": "j.status"}, "id,desc")
    return jsonify(page)


@bp.get("/jobs/<int:jid>")
def get_job(jid: int):
    job = load_owned("jobs", jid, "project.read")
    out = jobs.public(job)
    if job["tool_integration_id"]:
        out["integration"] = db.one("SELECT id, display_name, tool_type FROM tool_integrations WHERE id = ?",
                                    [job["tool_integration_id"]])
    out["evidence"] = db.query("SELECT id, file_name, file_size, sha256, is_raw, created_at FROM evidence "
                               "WHERE entity_type = 'JOB' AND entity_id = ? AND deleted_at IS NULL", [jid])
    return jsonify(out)


@bp.get("/jobs/<int:jid>/log")
def job_log(jid: int):
    job = load_owned("jobs", jid, "evidence.download")
    if not job["log_evidence_id"]:
        return jsonify({"log": None})
    ev = db.one("SELECT * FROM evidence WHERE id = ?", [job["log_evidence_id"]])
    text = evidence.storage().path(ev["storage_key"]).read_text(encoding="utf-8", errors="replace")
    return jsonify({"log": text[-200_000:]})


@bp.post("/jobs/<int:jid>/cancel")
def cancel_job(jid: int):
    job = load_owned("jobs", jid, "job.manage")
    try:
        return jsonify(jobs.public(jobs.cancel(job)))
    except jobs.JobError as exc:
        raise ApiError(400, exc.code, exc.message) from None


@bp.post("/jobs/<int:jid>/retry")
def retry_job(jid: int):
    job = load_owned("jobs", jid, "job.manage")
    try:
        return jsonify(jobs.public(jobs.retry(job, current_user()["id"]))), 202
    except jobs.JobError as exc:
        raise ApiError(400, exc.code, exc.message) from None
