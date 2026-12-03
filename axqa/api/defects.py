"""결함·조치·재검증 API (명세 4.8).

상태 흐름: OPEN → ASSIGNED → IN_PROGRESS → FIXED → RE_TEST → VERIFIED → CLOSED
- REJECTED(결함 아님), VERIFIED, CLOSED 전환과 등록 후 심각도 변경은 defect.approve 권한이 필요하다.
- CLOSED/VERIFIED 결함을 다시 OPEN 하면 재발(recurrence)로 기록한다.
- AI 는 결함 요약·분류·유사 결함 추천만 하고 심각도·종료를 확정하지 않는다.
"""
from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from .. import db
from ..services import audit, jobs, notifications, scoring
from .common import ApiError, Body, current_user, has_perm, load_owned, paginate, require_project

bp = Blueprint("defects", __name__)

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
PRIORITIES = ["P1", "P2", "P3"]
TRANSITIONS = {
    "OPEN": {"ASSIGNED", "IN_PROGRESS", "REJECTED"},
    "ASSIGNED": {"IN_PROGRESS", "OPEN", "REJECTED"},
    "IN_PROGRESS": {"FIXED", "ASSIGNED", "REJECTED"},
    "FIXED": {"RE_TEST", "IN_PROGRESS"},
    "RE_TEST": {"VERIFIED", "IN_PROGRESS"},
    "VERIFIED": {"CLOSED", "OPEN"},
    "REJECTED": {"OPEN"},
    "CLOSED": {"OPEN"},
}
APPROVAL_REQUIRED = {"VERIFIED", "CLOSED", "REJECTED"}


@bp.get("/projects/<int:pid>/defects")
def list_defects(pid: int):
    require_project(pid)
    where, params = "WHERE d.project_id = ? AND d.deleted_at IS NULL", [pid]
    for key in ("status", "severity"):
        if request.args.get(key):
            values = request.args[key].split(",")
            where += f" AND d.{key} IN ({','.join('?' for _ in values)})"
            params += values
    if request.args.get("open") == "1":
        where += " AND d.status NOT IN ('VERIFIED','CLOSED','REJECTED')"
    if request.args.get("q"):
        where += " AND (d.title LIKE ? OR d.defect_key LIKE ?)"
        params += [f"%{request.args['q']}%"] * 2
    return jsonify(paginate(
        "SELECT d.id, d.defect_key, d.title, d.severity, d.priority, d.status, d.assignee_id, u.display_name AS assignee_name, "
        "d.target_date, d.created_at, d.updated_at, d.recurrence, e.name AS environment_name "
        f"FROM defects d LEFT JOIN users u ON u.id = d.assignee_id LEFT JOIN environments e ON e.id = d.environment_id {where}",
        params, {"id": "d.id", "severity": "d.severity", "status": "d.status", "updated_at": "d.updated_at"}, "id,desc"))


def _validate_refs(pid: int, data: dict) -> None:
    checks = {
        "environment_id": "SELECT id FROM environments WHERE id = ? AND project_id = ?",
        "related_requirement_id": "SELECT id FROM requirements WHERE id = ? AND project_id = ?",
        "related_job_id": "SELECT id FROM jobs WHERE id = ? AND project_id = ?",
        "related_finding_id": "SELECT id FROM findings WHERE id = ? AND project_id = ?",
        "related_test_result_id": ("SELECT tr.id FROM test_results tr JOIN test_runs r ON r.id = tr.test_run_id "
                                   "WHERE tr.id = ? AND r.project_id = ?"),
        "assignee_id": "SELECT user_id FROM project_members WHERE user_id = ? AND project_id = ?",
    }
    for key, sql in checks.items():
        if data.get(key) and not db.one(sql, [data[key], pid]):
            raise ApiError(400, "VALIDATION_FAILED", f"{key}: 프로젝트에 속한 대상이 아닙니다.")


@bp.post("/projects/<int:pid>/defects")
def create_defect(pid: int):
    require_project(pid, "defect.create")
    user = current_user()
    b = Body()
    data = {
        "title": b.str("title", required=True, max_len=300),
        "description": b.str("description", max_len=10000),
        "reproduction_steps": b.str("reproduction_steps", max_len=10000),
        "severity": b.str("severity", required=True, choices=SEVERITIES),
        "priority": b.str("priority", default="P2", choices=PRIORITIES),
        "environment_id": b.int("environment_id"),
        "version_found": b.str("version_found", max_len=100),
        "assignee_id": b.int("assignee_id"),
        "target_date": b.date("target_date"),
        "related_test_result_id": b.int("related_test_result_id"),
        "related_requirement_id": b.int("related_requirement_id"),
        "related_job_id": b.int("related_job_id"),
        "related_finding_id": b.int("related_finding_id"),
    }
    b.check()
    _validate_refs(pid, data)
    now = db.utcnow()
    with db.transaction():
        n = (db.scalar("SELECT COUNT(*) FROM defects WHERE project_id = ?", [pid]) or 0) + 1
        project_key = db.scalar("SELECT project_key FROM projects WHERE id = ?", [pid])
        status = "ASSIGNED" if data["assignee_id"] else "OPEN"
        did = db.insert("defects", {**data, "project_id": pid, "defect_key": f"{project_key}-D{n:04d}", "status": status,
                                    "created_by": user["id"], "created_at": now, "updated_at": now})
        db.insert("defect_history", {"defect_id": did, "from_status": None, "to_status": status, "changes_json": data,
                                     "actor_id": user["id"], "created_at": now})
        audit.log("DEFECT_CREATE", "defect", did, pid, {"severity": data["severity"]}, after=data)
    if data["severity"] == "CRITICAL":
        notifications.notify_project(pid, "DEFECT_CRITICAL", f"Critical 결함 등록: {data['title']}", link=f"#/defects/{did}",
                                     dedup_key=f"defect:{did}")
    if data["assignee_id"]:
        notifications.notify_user(data["assignee_id"], pid, "DEFECT_ASSIGNED", f"결함이 배정되었습니다: {data['title']}",
                                  link=f"#/defects/{did}", dedup_key=f"assign:{did}:{data['assignee_id']}")
    scoring.recalculate(pid, f"defect:{did}", user["id"])
    return get_defect(did), 201


@bp.get("/defects/<int:did>")
def get_defect(did: int):
    row = load_owned("defects", did, "project.read")
    row["history"] = db.query(
        "SELECT h.*, u.display_name AS actor_name FROM defect_history h LEFT JOIN users u ON u.id = h.actor_id "
        "WHERE h.defect_id = ? ORDER BY h.id", [did])
    for h in row["history"]:
        h["changes"] = db.loads(h.pop("changes_json"), {})
    row["evidence"] = db.query("SELECT id, file_name, file_size, sha256, classification, created_at FROM evidence "
                               "WHERE entity_type = 'DEFECT' AND entity_id = ? AND deleted_at IS NULL", [did])
    if row["related_test_result_id"]:
        row["test_result"] = db.one(
            "SELECT tr.id, tr.test_run_id, tr.case_name, tr.result_status, tr.error_summary, r.tool_integration_id "
            "FROM test_results tr JOIN test_runs r ON r.id = tr.test_run_id WHERE tr.id = ?", [row["related_test_result_id"]])
    row["assignee_name"] = db.scalar("SELECT display_name FROM users WHERE id = ?", [row["assignee_id"]]) if row["assignee_id"] else None
    row["allowed_transitions"] = sorted(TRANSITIONS.get(row["status"], set()))
    return jsonify(row)


@bp.patch("/defects/<int:did>")
def update_defect(did: int):
    row = load_owned("defects", did, "defect.update")
    user = current_user()
    b = Body()
    changes: dict = {}
    for key, max_len in (("title", 300), ("description", 10000), ("reproduction_steps", 10000), ("root_cause", 10000),
                         ("resolution", 10000), ("version_found", 100)):
        if b.has(key):
            changes[key] = b.str(key, required=(key == "title"), max_len=max_len)
    if b.has("severity"):
        changes["severity"] = b.str("severity", required=True, choices=SEVERITIES)
    if b.has("priority"):
        changes["priority"] = b.str("priority", required=True, choices=PRIORITIES)
    for key in ("assignee_id", "environment_id", "related_requirement_id"):
        if b.has(key):
            changes[key] = b.int(key)
    if b.has("target_date"):
        changes["target_date"] = b.date("target_date")
    new_status = b.str("status", choices=list(TRANSITIONS)) if b.has("status") else None
    note = b.str("note", max_len=2000)
    b.check()
    _validate_refs(row["project_id"], changes)
    if "severity" in changes and changes["severity"] != row["severity"] and not has_perm("defect.approve"):
        raise ApiError(403, "FORBIDDEN", "등록된 결함의 심각도 변경은 승인 권한(defect.approve)이 필요합니다.")
    if new_status and new_status != row["status"]:
        if new_status not in TRANSITIONS[row["status"]]:
            raise ApiError(400, "INVALID_TRANSITION", f"{row['status']} → {new_status} 전환은 허용되지 않습니다.")
        if new_status in APPROVAL_REQUIRED and not has_perm("defect.approve"):
            raise ApiError(403, "FORBIDDEN", f"{new_status} 처리는 승인 권한(defect.approve)이 필요합니다.")
        if new_status == "FIXED" and not (changes.get("resolution") or row["resolution"]):
            raise ApiError(400, "VALIDATION_FAILED", "FIXED 처리 시 조치 내용(resolution)을 입력하세요.")
        changes["status"] = new_status
        if new_status == "CLOSED":
            changes["closed_at"] = db.utcnow()
        if new_status == "OPEN" and row["status"] in ("CLOSED", "VERIFIED"):
            changes["recurrence"] = 1
            changes["closed_at"] = None
    if changes.get("assignee_id") and row["status"] == "OPEN" and "status" not in changes:
        changes["status"] = "ASSIGNED"
    if not changes:
        return get_defect(did)
    changes["updated_at"] = db.utcnow()
    with db.transaction():
        db.update("defects", did, changes)
        db.insert("defect_history", {"defect_id": did, "from_status": row["status"], "to_status": changes.get("status", row["status"]),
                                     "changes_json": {k: v for k, v in changes.items() if k != "updated_at"}, "note": note,
                                     "actor_id": user["id"], "created_at": db.utcnow()})
        audit.log("DEFECT_UPDATE", "defect", did, row["project_id"], {"status": changes.get("status"), "note": note},
                  before=row, after=changes)
    if changes.get("assignee_id") and changes["assignee_id"] != row["assignee_id"]:
        notifications.notify_user(changes["assignee_id"], row["project_id"], "DEFECT_ASSIGNED",
                                  f"결함이 배정되었습니다: {row['title']}", link=f"#/defects/{did}",
                                  dedup_key=f"assign:{did}:{changes['assignee_id']}")
    scoring.recalculate(row["project_id"], f"defect:{did}", user["id"])
    return get_defect(did)


@bp.post("/defects/<int:did>/retest")
def retest(did: int):
    """FIXED 결함을 RE_TEST 로 전환하고, 연결된 자동화 도구가 있으면 재실행 작업을 등록한다."""
    row = load_owned("defects", did, "defect.update")
    user = current_user()
    if row["status"] not in ("FIXED", "RE_TEST"):
        raise ApiError(400, "INVALID_TRANSITION", "FIXED 상태의 결함만 재검증할 수 있습니다.")
    job = None
    integration_id = db.scalar(
        "SELECT r.tool_integration_id FROM test_results tr JOIN test_runs r ON r.id = tr.test_run_id WHERE tr.id = ?",
        [row["related_test_result_id"]]) if row["related_test_result_id"] else None
    with db.transaction():
        if row["status"] == "FIXED":
            db.update("defects", did, {"status": "RE_TEST", "updated_at": db.utcnow()})
            db.insert("defect_history", {"defect_id": did, "from_status": "FIXED", "to_status": "RE_TEST",
                                         "note": "재검증 요청", "actor_id": user["id"], "created_at": db.utcnow()})
    if integration_id:
        integration = db.one("SELECT * FROM tool_integrations WHERE id = ? AND deleted_at IS NULL", [integration_id])
        from ..integrations import registry
        if integration and "run" in registry.get(integration["tool_type"]).capabilities:
            require_project(row["project_id"], "test.execute")
            try:
                job = jobs.public(jobs.submit(row["project_id"], "TOOL_RUN", user["id"], integration=integration,
                                              payload={"retest_defect_id": did},
                                              settings=current_app.extensions["axqa_settings"]))
            except jobs.JobError as exc:
                raise ApiError(400, exc.code, exc.message) from None
    audit.log("DEFECT_RETEST", "defect", did, row["project_id"], {"job_id": job["id"] if job else None})
    out = get_defect(did).get_json()
    out["retest_job"] = job
    return jsonify(out)
