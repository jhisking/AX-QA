"""품질 정책·대시보드·스냅샷·측정값·보안 점검 결과·보고서 API (명세 4.3, 4.7, 4.10, 7장)."""
from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request, send_file

from .. import db
from ..security import rbac
from ..services import audit, catalog, evidence, jobs, policies, reports, scoring
from .common import ApiError, Body, arg_int, current_user, load_owned, require_project

bp = Blueprint("quality", __name__)


# ---------- 정책 ----------
@bp.get("/metric-catalog")
def metric_catalog():
    current_user()
    return jsonify({
        "areas": [{"code": k, "name": v} for k, v in catalog.AREAS.items()],
        "metrics": [{"metric_code": k, "metric_name": v[0], "category": v[1], "direction": v[2], "unit": v[3],
                     "formula_definition": v[4], "target_value": v[5], "warning_value": v[6], "blocking_value": v[7],
                     "mandatory": v[8]} for k, v in catalog.METRICS.items()],
        "templates": [{"code": k, "name": v["name"], "areas": v["areas"]} for k, v in catalog.TEMPLATES.items()],
    })


@bp.get("/projects/<int:pid>/policies")
def list_policies(pid: int):
    require_project(pid)
    return jsonify(policies.list_policies(pid))


@bp.get("/policies/<int:policy_id>")
def get_policy(policy_id: int):
    load_owned("quality_policies", policy_id, "project.read")
    return jsonify(policies.get_policy(policy_id))


@bp.post("/projects/<int:pid>/policies")
def create_policy(pid: int):
    """새 DRAFT 버전. template_code 로 템플릿 적용하거나 definition(areas, metrics)을 직접 전달한다."""
    require_project(pid, "policy.manage")
    user = current_user()
    b = Body()
    template = b.str("template_code", choices=list(catalog.TEMPLATES))
    definition = b.obj("definition")
    reason = b.str("change_reason", required=True, max_len=1000)
    b.check()
    try:
        defn = policies.template_definition(template) if template else definition
        if not isinstance(defn, dict):
            raise ApiError(400, "VALIDATION_FAILED", "template_code 또는 definition 이 필요합니다.")
        if definition and template:
            defn.update({k: v for k, v in definition.items() if k in ("policy_name", "na_redistribution")})
        new_id = policies.create_version(pid, defn, user["id"], reason)
    except policies.PolicyError as exc:
        raise ApiError(400, exc.code, exc.message, exc.details) from None
    return jsonify(policies.get_policy(new_id)), 201


@bp.post("/policies/<int:policy_id>/approve")
def approve_policy(policy_id: int):
    row = load_owned("quality_policies", policy_id, "policy.approve")
    try:
        policies.approve(policy_id, current_user()["id"])
    except policies.PolicyError as exc:
        raise ApiError(400, exc.code, exc.message) from None
    scoring.recalculate(row["project_id"], f"policy:{policy_id}", current_user()["id"])
    return jsonify(policies.get_policy(policy_id))


# ---------- 대시보드 ----------
def _score(pid: int) -> dict | None:
    policy = policies.active_policy(pid)
    if not policy:
        return None
    env_id = arg_int("environment_id")
    if env_id and not db.one("SELECT id FROM environments WHERE id = ? AND project_id = ?", [env_id, pid]):
        raise ApiError(400, "VALIDATION_FAILED", "프로젝트의 환경이 아닙니다.")
    return scoring.calculate(policy, pid, request.args.get("period_start") or None,
                             request.args.get("period_end") or None, env_id)


@bp.get("/projects/<int:pid>/dashboard")
def dashboard(pid: int):
    require_project(pid)
    score = _score(pid)
    trend = db.query("SELECT id, total_score, gate_status, policy_version, calculated_at FROM quality_snapshots "
                     "WHERE project_id = ? AND environment_id IS NULL ORDER BY id DESC LIMIT 30", [pid])[::-1]
    test_trend = db.query(
        "SELECT r.id, r.completed_at, s.name AS suite, SUM(tr.result_status = 'PASS') AS passed, "
        "SUM(tr.result_status IN ('FAIL','ERROR')) AS failed, COUNT(tr.id) AS total FROM test_runs r "
        "LEFT JOIN test_suites s ON s.id = r.suite_id LEFT JOIN test_results tr ON tr.test_run_id = r.id "
        "WHERE r.project_id = ? GROUP BY r.id ORDER BY r.id DESC LIMIT 20", [pid])[::-1]
    ai_trend = db.query(
        "SELECT metric_code, value, measured_at FROM measurements WHERE project_id = ? AND metric_code IN "
        "('AI_PASS_RATE','FAITHFULNESS','HALLUCINATION_RATE','ANSWER_RELEVANCY','CONTEXT_PRECISION','CONTEXT_RECALL',"
        "'AGENT_TASK_SUCCESS') ORDER BY id DESC LIMIT 200", [pid])[::-1]
    perf_trend = db.query(
        "SELECT metric_code, value, measured_at FROM measurements WHERE project_id = ? AND metric_code IN "
        "('PERF_P95_MS','PERF_ERROR_RATE') ORDER BY id DESC LIMIT 60", [pid])[::-1]
    defects = db.query("SELECT severity, COUNT(*) AS n FROM defects WHERE project_id = ? AND deleted_at IS NULL "
                       "AND status NOT IN ('VERIFIED','CLOSED','REJECTED') GROUP BY severity", [pid])
    findings = db.query("SELECT severity, COUNT(*) AS n FROM findings WHERE project_id = ? AND status = 'OPEN' "
                        "GROUP BY severity", [pid])
    recent_jobs = db.query(
        "SELECT j.id, j.job_type, j.status, j.created_at, j.completed_at, j.error_message, t.display_name AS integration_name "
        "FROM jobs j LEFT JOIN tool_integrations t ON t.id = j.tool_integration_id WHERE j.project_id = ? "
        "ORDER BY j.id DESC LIMIT 10", [pid])
    integrations_status = db.query(
        "SELECT id, display_name, tool_type, connection_status, last_checked_at, last_success_run_at "
        "FROM tool_integrations WHERE project_id = ? AND deleted_at IS NULL", [pid])
    latest_run = db.one(
        "SELECT SUM(tr.result_status = 'PASS') AS passed, COUNT(tr.id) AS total, "
        "SUM(tr.result_status NOT IN ('NOT_RUN','SKIPPED')) AS executed FROM test_results tr "
        "WHERE tr.test_run_id IN (SELECT MAX(id) FROM test_runs WHERE project_id = ? GROUP BY suite_id)", [pid])
    actions = []
    if score:
        actions = [r for r in score["gate_reasons"]]
    open_critical = db.query("SELECT id, defect_key, title, status FROM defects WHERE project_id = ? AND severity = 'CRITICAL' "
                             "AND deleted_at IS NULL AND status NOT IN ('VERIFIED','CLOSED','REJECTED') LIMIT 5", [pid])
    for d in open_critical:
        actions.append({"level": "FAIL", "message": f"Critical 결함 {d['defect_key']}: {d['title']}", "link": f"#/defects/{d['id']}"})
    for j in recent_jobs:
        if j["status"] in ("FAILED", "TIMEOUT"):
            actions.append({"level": "WARN", "message": f"작업 #{j['id']} {j['status']}: {j['error_message'] or ''}"[:200],
                            "link": f"#/jobs/{j['id']}"})
    return jsonify({
        "score": score, "trend": trend, "test_trend": test_trend, "ai_trend": ai_trend, "perf_trend": perf_trend,
        "open_defects_by_severity": defects, "open_findings_by_severity": findings, "recent_jobs": recent_jobs,
        "integrations": integrations_status, "latest_tests": latest_run, "actions": actions[:20],
    })


@bp.get("/dashboard/overview")
def overview():
    user = current_user()
    pids = rbac.visible_project_ids(user["id"])
    sql = "SELECT id, project_key, name, project_type, status, customer_name FROM projects WHERE deleted_at IS NULL"
    params: list = []
    if pids is not None:
        sql += f" AND id IN ({','.join('?' for _ in pids) or 'NULL'})"
        params = pids
    out = []
    for p in db.query(sql + " ORDER BY name", params):
        snap = db.one("SELECT total_score, gate_status, calculated_at, policy_version FROM quality_snapshots "
                      "WHERE project_id = ? AND environment_id IS NULL ORDER BY id DESC LIMIT 1", [p["id"]])
        p["snapshot"] = snap
        p["open_defects"] = db.scalar("SELECT COUNT(*) FROM defects WHERE project_id = ? AND deleted_at IS NULL "
                                      "AND status NOT IN ('VERIFIED','CLOSED','REJECTED')", [p["id"]])
        p["open_critical"] = db.scalar("SELECT COUNT(*) FROM defects WHERE project_id = ? AND deleted_at IS NULL AND "
                                       "severity = 'CRITICAL' AND status NOT IN ('VERIFIED','CLOSED','REJECTED')", [p["id"]])
        p["failed_jobs_7d"] = db.scalar("SELECT COUNT(*) FROM jobs WHERE project_id = ? AND status IN ('FAILED','TIMEOUT') "
                                        "AND created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-7 day')", [p["id"]])
        out.append(p)
    return jsonify(out)


@bp.get("/projects/<int:pid>/quality-snapshots")
def list_snapshots(pid: int):
    require_project(pid)
    rows = db.query("SELECT id, policy_version, environment_id, period_start, period_end, total_score, gate_status, trigger, "
                    "calculated_at FROM quality_snapshots WHERE project_id = ? ORDER BY id DESC LIMIT 200", [pid])
    return jsonify(rows)


@bp.get("/quality-snapshots/<int:sid>")
def get_snapshot(sid: int):
    row = load_owned("quality_snapshots", sid, "project.read")
    row["detail"] = db.loads(row.pop("metrics_json"), {})
    return jsonify(row)


@bp.post("/projects/<int:pid>/quality-snapshots")
def create_snapshot(pid: int):
    require_project(pid, "report.generate")
    score = _score(pid)
    if not score:
        raise ApiError(400, "NO_POLICY", "활성 품질 정책이 없습니다.")
    sid = scoring.save_snapshot(pid, score, "manual", current_user()["id"])
    audit.log("SNAPSHOT_CREATE", "quality_snapshot", sid, pid, {"total": score["total_score"], "gate": score["gate_status"]})
    return jsonify({"id": sid, **score}), 201


# ---------- 측정값·보안 점검 결과 ----------
@bp.get("/projects/<int:pid>/measurements")
def list_measurements(pid: int):
    require_project(pid)
    codes = [c for c in request.args.get("metric_codes", "").split(",") if c]
    sql = ("SELECT m.*, t.display_name AS integration_name FROM measurements m "
           "LEFT JOIN tool_integrations t ON t.id = m.tool_integration_id WHERE m.project_id = ?")
    params: list = [pid]
    if codes:
        sql += f" AND m.metric_code IN ({','.join('?' for _ in codes)})"
        params += codes
    if request.args.get("prefix"):
        sql += " AND m.metric_code LIKE ?"
        params.append(request.args["prefix"].replace("%", "") + "%")
    return jsonify(db.query(sql + " ORDER BY m.id DESC LIMIT 500", params))


@bp.get("/projects/<int:pid>/findings")
def list_findings(pid: int):
    require_project(pid)
    sql = ("SELECT f.*, t.display_name AS integration_name FROM findings f LEFT JOIN tool_integrations t "
           "ON t.id = f.tool_integration_id WHERE f.project_id = ?")
    params: list = [pid]
    for key in ("status", "severity", "category"):
        if request.args.get(key):
            sql += f" AND f.{key} = ?"
            params.append(request.args[key])
    order = ("CASE f.severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END, f.id DESC")
    return jsonify(db.query(f"{sql} ORDER BY {order} LIMIT 1000", params))


@bp.patch("/findings/<int:fid>")
def update_finding(fid: int):
    row = load_owned("findings", fid, "finding.manage")
    b = Body()
    status = b.str("status", required=True, choices=["OPEN", "ACCEPTED_RISK", "FALSE_POSITIVE", "RESOLVED"])
    reason = b.str("reason", required=True, max_len=1000)
    b.check()
    db.update("findings", fid, {"status": status, "resolved_at": db.utcnow() if status != "OPEN" else None})
    audit.log("FINDING_STATUS", "finding", fid, row["project_id"], {"from": row["status"], "to": status, "reason": reason})
    scoring.recalculate(row["project_id"], f"finding:{fid}", current_user()["id"])
    return jsonify(db.one("SELECT * FROM findings WHERE id = ?", [fid]))


# ---------- 보고서 ----------
@bp.get("/report-types")
def report_types():
    current_user()
    return jsonify({"types": [{"code": k, "name": v["name"]} for k, v in reports.REPORT_TYPES.items()],
                    "formats": list(reports.FORMATS)})


@bp.get("/projects/<int:pid>/reports")
def list_reports(pid: int):
    require_project(pid, "report.read")
    return jsonify(db.query(
        "SELECT r.*, e.sha256, e.file_size, u.display_name AS created_by_name FROM reports r "
        "LEFT JOIN evidence e ON e.id = r.evidence_id LEFT JOIN users u ON u.id = r.created_by "
        "WHERE r.project_id = ? ORDER BY r.id DESC LIMIT 200", [pid]))


@bp.post("/projects/<int:pid>/reports")
def create_report(pid: int):
    require_project(pid, "report.generate")
    user = current_user()
    b = Body()
    rtype = b.str("report_type", required=True, choices=list(reports.REPORT_TYPES))
    fmt = b.str("format", required=True, choices=list(reports.FORMATS))
    params = {"period_start": b.str("period_start", max_len=30), "period_end": b.str("period_end", max_len=30),
              "environment_id": b.int("environment_id")}
    b.check()
    params = {k: v for k, v in params.items() if v}
    rid = reports.create(pid, rtype, fmt, params, user["id"])
    job = jobs.submit(pid, "REPORT", user["id"], payload={"report_id": rid}, correlation_id=g.correlation_id,
                      settings=current_app.extensions["axqa_settings"])
    db.update("reports", rid, {"job_id": job["id"]})
    return jsonify(db.one("SELECT * FROM reports WHERE id = ?", [rid])), 202


@bp.get("/reports/<int:rid>")
def get_report(rid: int):
    return jsonify(load_owned("reports", rid, "report.read"))


@bp.get("/reports/<int:rid>/download")
def download_report(rid: int):
    row = load_owned("reports", rid, "report.read")
    if row["status"] != "SUCCEEDED" or not row["evidence_id"]:
        raise ApiError(409, "NOT_READY", "보고서가 아직 생성되지 않았습니다.")
    ev = db.one("SELECT * FROM evidence WHERE id = ?", [row["evidence_id"]])
    audit.log("REPORT_DOWNLOAD", "report", rid, row["project_id"], {"sha256": ev["sha256"]})
    return send_file(evidence.storage().path(ev["storage_key"]), mimetype=ev["mime_type"], as_attachment=True,
                     download_name=ev["file_name"])
