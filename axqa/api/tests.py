"""요구사항·테스트 스위트·케이스·실행·결과 API (명세 4.3 추적성, 4.4)."""
from __future__ import annotations

import csv
import io
import json

from flask import Blueprint, g, jsonify, request

from .. import db
from ..services import audit, scoring
from .common import ApiError, Body, arg_int, current_user, load_owned, paginate, require_project

bp = Blueprint("tests", __name__)

PRIORITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
TEST_TYPES = ["FUNCTIONAL", "API", "UI", "INTEGRATION", "REGRESSION", "PERFORMANCE", "SECURITY", "DATA", "LLM", "RAG", "AGENT"]
RESULT_STATUSES = ["PASS", "FAIL", "BLOCKED", "SKIPPED", "NOT_RUN", "ERROR"]


# ---------- 요구사항 ----------
@bp.get("/projects/<int:pid>/requirements")
def list_requirements(pid: int):
    require_project(pid)
    return jsonify(db.query(
        "SELECT r.*, (SELECT COUNT(*) FROM test_cases tc WHERE tc.requirement_id = r.id AND tc.deleted_at IS NULL) AS case_count, "
        "(SELECT COUNT(*) FROM defects d WHERE d.related_requirement_id = r.id AND d.deleted_at IS NULL) AS defect_count "
        "FROM requirements r WHERE r.project_id = ? AND r.deleted_at IS NULL ORDER BY r.requirement_key", [pid]))


def _req_body(b: Body, creating: bool) -> dict:
    data = {
        "requirement_key": b.str("requirement_key", required=creating, max_len=50),
        "title": b.str("title", required=creating, max_len=300),
        "description": b.str("description", max_len=8000),
        "priority": b.str("priority", choices=PRIORITIES),
        "status": b.str("status", choices=["ACTIVE", "DEPRECATED"]),
        "source_reference": b.str("source_reference", max_len=500),
    }
    b.check()
    return {k: v for k, v in data.items() if v is not None or b.has(k)}


@bp.post("/projects/<int:pid>/requirements")
def create_requirement(pid: int):
    require_project(pid, "test.manage")
    data = _req_body(Body(), True)
    if db.one("SELECT id FROM requirements WHERE project_id = ? AND requirement_key = ?", [pid, data["requirement_key"]]):
        raise ApiError(409, "DUPLICATE", "이미 있는 요구사항 ID입니다.")
    now = db.utcnow()
    rid = db.insert("requirements", {"priority": "MEDIUM", **data, "project_id": pid, "created_at": now, "updated_at": now})
    audit.log("REQUIREMENT_CREATE", "requirement", rid, pid, after=data)
    return jsonify(db.one("SELECT * FROM requirements WHERE id = ?", [rid])), 201


@bp.put("/requirements/<int:rid>")
def update_requirement(rid: int):
    row = load_owned("requirements", rid, "test.manage")
    data = _req_body(Body(), False)
    data["updated_at"] = db.utcnow()
    db.update("requirements", rid, data)
    audit.log("REQUIREMENT_UPDATE", "requirement", rid, row["project_id"], before=row, after=data)
    return jsonify(db.one("SELECT * FROM requirements WHERE id = ?", [rid]))


@bp.delete("/requirements/<int:rid>")
def delete_requirement(rid: int):
    row = load_owned("requirements", rid, "test.manage")
    db.update("requirements", rid, {"deleted_at": db.utcnow()})
    audit.log("REQUIREMENT_DELETE", "requirement", rid, row["project_id"])
    return jsonify({"ok": True})


@bp.get("/projects/<int:pid>/traceability")
def traceability(pid: int):
    """요구사항 → 테스트 케이스 → 최근 결과 → 결함 추적표."""
    require_project(pid)
    rows = db.query(
        "SELECT r.id AS requirement_id, r.requirement_key, r.title AS requirement_title, r.priority, "
        "tc.id AS test_case_id, tc.case_key, tc.title AS case_title, tc.mandatory, "
        "(SELECT tr.result_status FROM test_results tr WHERE tr.test_case_id = tc.id ORDER BY tr.id DESC LIMIT 1) AS last_result, "
        "(SELECT tr.executed_at FROM test_results tr WHERE tr.test_case_id = tc.id ORDER BY tr.id DESC LIMIT 1) AS last_executed_at "
        "FROM requirements r LEFT JOIN test_cases tc ON tc.requirement_id = r.id AND tc.deleted_at IS NULL "
        "WHERE r.project_id = ? AND r.deleted_at IS NULL ORDER BY r.requirement_key, tc.case_key", [pid])
    defects = db.query("SELECT id, defect_key, title, severity, status, related_requirement_id, related_test_result_id "
                       "FROM defects WHERE project_id = ? AND deleted_at IS NULL", [pid])
    by_req: dict = {}
    for d in defects:
        if d["related_requirement_id"]:
            by_req.setdefault(d["related_requirement_id"], []).append(d)
    for r in rows:
        r["defects"] = by_req.get(r["requirement_id"], [])
    return jsonify(rows)


# ---------- 스위트 ----------
@bp.get("/projects/<int:pid>/test-suites")
def list_suites(pid: int):
    require_project(pid)
    return jsonify(db.query(
        "SELECT s.*, t.display_name AS integration_name, "
        "(SELECT COUNT(*) FROM test_cases c WHERE c.suite_id = s.id AND c.deleted_at IS NULL) AS case_count, "
        "(SELECT MAX(r.completed_at) FROM test_runs r WHERE r.suite_id = s.id) AS last_run_at "
        "FROM test_suites s LEFT JOIN tool_integrations t ON t.id = s.integration_id "
        "WHERE s.project_id = ? AND s.deleted_at IS NULL ORDER BY s.id", [pid]))


def _suite_body(b: Body, creating: bool, pid: int) -> dict:
    data = {
        "name": b.str("name", required=creating, max_len=200),
        "test_type": b.str("test_type", required=creating, choices=TEST_TYPES),
        "description": b.str("description", max_len=4000),
        "integration_id": b.int("integration_id"),
        "status": b.str("status", choices=["ACTIVE", "INACTIVE"]),
    }
    b.check()
    if data.get("integration_id") and not db.one("SELECT id FROM tool_integrations WHERE id = ? AND project_id = ?",
                                                 [data["integration_id"], pid]):
        raise ApiError(400, "VALIDATION_FAILED", "프로젝트의 도구 연계가 아닙니다.")
    return {k: v for k, v in data.items() if v is not None or b.has(k)}


@bp.post("/projects/<int:pid>/test-suites")
def create_suite(pid: int):
    require_project(pid, "test.manage")
    data = _suite_body(Body(), True, pid)
    now = db.utcnow()
    sid = db.insert("test_suites", {**data, "project_id": pid, "created_at": now, "updated_at": now})
    audit.log("SUITE_CREATE", "test_suite", sid, pid, after=data)
    return jsonify(db.one("SELECT * FROM test_suites WHERE id = ?", [sid])), 201


@bp.put("/test-suites/<int:sid>")
def update_suite(sid: int):
    row = load_owned("test_suites", sid, "test.manage")
    data = _suite_body(Body(), False, row["project_id"])
    data["updated_at"] = db.utcnow()
    data["version"] = row["version"] + 1
    db.update("test_suites", sid, data)
    audit.log("SUITE_UPDATE", "test_suite", sid, row["project_id"], before=row, after=data)
    return jsonify(db.one("SELECT * FROM test_suites WHERE id = ?", [sid]))


@bp.delete("/test-suites/<int:sid>")
def delete_suite(sid: int):
    row = load_owned("test_suites", sid, "test.manage")
    db.update("test_suites", sid, {"deleted_at": db.utcnow()})
    audit.log("SUITE_DELETE", "test_suite", sid, row["project_id"])
    return jsonify({"ok": True})


# ---------- 케이스 ----------
@bp.get("/test-suites/<int:sid>/cases")
def list_cases(sid: int):
    load_owned("test_suites", sid, "project.read")
    rows = db.query(
        "SELECT c.*, r.requirement_key, "
        "(SELECT tr.result_status FROM test_results tr WHERE tr.test_case_id = c.id ORDER BY tr.id DESC LIMIT 1) AS last_result "
        "FROM test_cases c LEFT JOIN requirements r ON r.id = c.requirement_id "
        "WHERE c.suite_id = ? AND c.deleted_at IS NULL ORDER BY c.case_key", [sid])
    for r in rows:
        r["steps"] = db.loads(r.pop("steps_json"), [])
        r["mandatory"] = bool(r["mandatory"])
    return jsonify(rows)


def _case_body(b: Body, creating: bool, pid: int) -> dict:
    data = {
        "case_key": b.str("case_key", max_len=50),
        "title": b.str("title", required=creating, max_len=300),
        "precondition": b.str("precondition", max_len=4000),
        "input_data": b.str("input_data", max_len=4000),
        "expected_result": b.str("expected_result", max_len=4000),
        "priority": b.str("priority", choices=PRIORITIES),
        "automation_type": b.str("automation_type", choices=["MANUAL", "AUTOMATED"]),
        "external_key": b.str("external_key", max_len=500),
        "requirement_id": b.int("requirement_id"),
        "status": b.str("status", choices=["ACTIVE", "INACTIVE"]),
    }
    if b.has("mandatory"):
        data["mandatory"] = b.bool("mandatory")
    steps = b.obj("steps") if b.has("steps") else None
    b.check()
    if steps is not None:
        data["steps_json"] = [str(s)[:1000] for s in steps][:100]
    if data.get("requirement_id") and not db.one("SELECT id FROM requirements WHERE id = ? AND project_id = ?",
                                                 [data["requirement_id"], pid]):
        raise ApiError(400, "VALIDATION_FAILED", "프로젝트의 요구사항이 아닙니다.")
    return {k: v for k, v in data.items() if v is not None or b.has(k)}


def _insert_case(suite: dict, data: dict) -> int:
    if not data.get("case_key"):
        n = (db.scalar("SELECT COUNT(*) FROM test_cases WHERE suite_id = ?", [suite["id"]]) or 0) + 1
        data["case_key"] = f"TC-{suite['id']}-{n:04d}"
    if db.one("SELECT id FROM test_cases WHERE suite_id = ? AND case_key = ?", [suite["id"], data["case_key"]]):
        raise ApiError(409, "DUPLICATE", f"이미 있는 케이스 ID입니다: {data['case_key']}")
    now = db.utcnow()
    return db.insert("test_cases", {"priority": "MEDIUM", **data, "suite_id": suite["id"], "created_at": now, "updated_at": now})


@bp.post("/test-suites/<int:sid>/cases")
def create_case(sid: int):
    suite = load_owned("test_suites", sid, "test.manage")
    data = _case_body(Body(), True, suite["project_id"])
    cid = _insert_case(suite, data)
    audit.log("TEST_CASE_CREATE", "test_case", cid, suite["project_id"], after=data)
    return jsonify(db.one("SELECT * FROM test_cases WHERE id = ?", [cid])), 201


def _case_owned(cid: int, perm: str) -> dict:
    row = db.one("SELECT c.*, s.project_id FROM test_cases c JOIN test_suites s ON s.id = c.suite_id WHERE c.id = ? "
                 "AND c.deleted_at IS NULL", [cid])
    if not row:
        raise ApiError(404, "NOT_FOUND", "테스트 케이스를 찾을 수 없습니다.")
    require_project(row["project_id"], perm)
    return row


@bp.put("/test-cases/<int:cid>")
def update_case(cid: int):
    row = _case_owned(cid, "test.manage")
    data = _case_body(Body(), False, row["project_id"])
    data["updated_at"] = db.utcnow()
    data["version"] = row["version"] + 1
    db.update("test_cases", cid, data)
    audit.log("TEST_CASE_UPDATE", "test_case", cid, row["project_id"], before=row, after=data)
    return jsonify(db.one("SELECT * FROM test_cases WHERE id = ?", [cid]))


@bp.delete("/test-cases/<int:cid>")
def delete_case(cid: int):
    row = _case_owned(cid, "test.manage")
    db.update("test_cases", cid, {"deleted_at": db.utcnow()})
    audit.log("TEST_CASE_DELETE", "test_case", cid, row["project_id"])
    return jsonify({"ok": True})


@bp.post("/test-suites/<int:sid>/cases/import")
def import_cases(sid: int):
    """CSV/XLSX 가져오기. 열: case_key,title,precondition,steps(줄바꿈 구분),input_data,expected_result,priority,requirement_key,external_key,mandatory"""
    suite = load_owned("test_suites", sid, "test.manage")
    f = request.files.get("file")
    if not f or not f.filename:
        raise ApiError(400, "VALIDATION_FAILED", "파일을 선택하세요.")
    name = f.filename.lower()
    if name.endswith(".csv"):
        text = f.read().decode("utf-8-sig", errors="replace")
        rows = list(csv.DictReader(io.StringIO(text)))
    elif name.endswith(".xlsx"):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(f.read()), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        header = [str(h or "").strip() for h in next(it, [])]
        rows = [{header[i]: ("" if v is None else str(v)) for i, v in enumerate(r) if i < len(header)} for r in it]
    else:
        raise ApiError(400, "VALIDATION_FAILED", "CSV 또는 XLSX 파일만 가져올 수 있습니다.")
    reqs = {r["requirement_key"]: r["id"] for r in db.query(
        "SELECT id, requirement_key FROM requirements WHERE project_id = ? AND deleted_at IS NULL", [suite["project_id"]])}
    created, errors = [], []
    with db.transaction():
        for i, r in enumerate(rows, start=2):
            title = (r.get("title") or "").strip()
            if not title:
                if any((v or "").strip() for v in r.values()):
                    errors.append({"row": i, "message": "title 이 비어 있습니다."})
                continue
            priority = (r.get("priority") or "MEDIUM").strip().upper()
            req_key = (r.get("requirement_key") or "").strip()
            if req_key and req_key not in reqs:
                errors.append({"row": i, "message": f"요구사항 {req_key} 없음(연결하지 않고 등록)"})
            data = {
                "case_key": (r.get("case_key") or "").strip() or None, "title": title[:300],
                "precondition": r.get("precondition") or None,
                "steps_json": [s.strip() for s in (r.get("steps") or "").splitlines() if s.strip()],
                "input_data": r.get("input_data") or None, "expected_result": r.get("expected_result") or None,
                "priority": priority if priority in PRIORITIES else "MEDIUM", "requirement_id": reqs.get(req_key),
                "external_key": r.get("external_key") or None,
                "mandatory": str(r.get("mandatory", "1")).strip().lower() not in ("0", "false", "n", "no", "아니오"),
            }
            try:
                created.append(_insert_case(suite, data))
            except ApiError as exc:
                errors.append({"row": i, "message": exc.message})
    audit.log("TEST_CASE_IMPORT", "test_suite", sid, suite["project_id"], {"created": len(created), "errors": len(errors)})
    return jsonify({"created": len(created), "errors": errors})


# ---------- 실행·결과 ----------
@bp.get("/projects/<int:pid>/test-runs")
def list_runs(pid: int):
    require_project(pid)
    where, params = "WHERE r.project_id = ?", [pid]
    suite_id = arg_int("suite_id")
    if suite_id:
        where += " AND r.suite_id = ?"
        params.append(suite_id)
    return jsonify(paginate(
        "SELECT r.id, r.suite_id, s.name AS suite_name, r.run_type, r.tool_type, r.tool_version, r.status, "
        "r.started_at, r.completed_at, r.commit_sha, r.job_id, e.name AS environment_name, u.display_name AS triggered_by_name, "
        "(SELECT COUNT(*) FROM test_results tr WHERE tr.test_run_id = r.id) AS total, "
        "(SELECT COUNT(*) FROM test_results tr WHERE tr.test_run_id = r.id AND tr.result_status = 'PASS') AS passed, "
        "(SELECT COUNT(*) FROM test_results tr WHERE tr.test_run_id = r.id AND tr.result_status IN ('FAIL','ERROR')) AS failed "
        f"FROM test_runs r LEFT JOIN test_suites s ON s.id = r.suite_id LEFT JOIN environments e ON e.id = r.environment_id "
        f"LEFT JOIN users u ON u.id = r.triggered_by {where}", params, {"id": "r.id"}, "id,desc"))


@bp.post("/test-runs")
def create_manual_run():
    """수동 테스트 실행 결과 등록. 자동 실행은 POST /integrations/{id}/run 을 사용한다."""
    b = Body()
    suite_id = b.int("suite_id", required=True)
    environment_id = b.int("environment_id")
    results = b.obj("results", []) or []
    commit_sha = b.str("commit_sha", max_len=64)
    b.check()
    suite = load_owned("test_suites", suite_id, "test.execute")
    pid = suite["project_id"]
    user = current_user()
    if environment_id and not db.one("SELECT id FROM environments WHERE id = ? AND project_id = ?", [environment_id, pid]):
        raise ApiError(400, "VALIDATION_FAILED", "프로젝트의 환경이 아닙니다.")
    if not results:
        raise ApiError(400, "VALIDATION_FAILED", "결과(results)가 한 건 이상 필요합니다.")
    cases = {c["id"]: c for c in db.query("SELECT id, title FROM test_cases WHERE suite_id = ? AND deleted_at IS NULL", [suite_id])}
    now = db.utcnow()
    with db.transaction():
        run_id = db.insert("test_runs", {
            "project_id": pid, "suite_id": suite_id, "environment_id": environment_id, "run_type": "MANUAL",
            "status": "COMPLETED", "started_at": now, "completed_at": now, "triggered_by": user["id"],
            "commit_sha": commit_sha, "correlation_id": g.correlation_id, "created_at": now,
        })
        counts: dict = {}
        for r in results:
            cid = r.get("test_case_id")
            status = r.get("status")
            if cid not in cases or status not in RESULT_STATUSES:
                raise ApiError(400, "VALIDATION_FAILED", f"잘못된 결과 항목: {json.dumps(r, ensure_ascii=False)[:200]}")
            counts[status] = counts.get(status, 0) + 1
            db.insert("test_results", {
                "test_run_id": run_id, "test_case_id": cid, "case_name": cases[cid]["title"], "result_status": status,
                "actual_result": str(r.get("actual_result") or "")[:4000] or None,
                "error_summary": str(r.get("error_summary") or "")[:4000] or None,
                "executed_by": user["id"], "executed_at": now,
            })
        db.update("test_runs", run_id, {"summary_json": counts})
        executed = sum(v for k, v in counts.items() if k not in ("SKIPPED", "NOT_RUN"))
        if suite["test_type"] in ("FUNCTIONAL", "API", "UI", "INTEGRATION", "REGRESSION") and executed:
            from ..services.ingest import emit
            emit(pid, "FUNC_PASS_RATE", counts.get("PASS", 0) * 100.0 / executed, numerator=counts.get("PASS", 0),
                 denominator=executed, group_key=f"suite:{suite_id}", source_type="TEST_RUN", source_id=run_id,
                 environment_id=environment_id, commit_sha=commit_sha, tool_version="manual")
        audit.log("TEST_RUN_MANUAL", "test_run", run_id, pid, {"counts": counts})
    scoring.recalculate(pid, f"test_run:{run_id}", user["id"])
    return get_run(run_id), 201


@bp.get("/test-runs/<int:rid>")
def get_run(rid: int):
    row = load_owned("test_runs", rid, "project.read")
    row["summary"] = db.loads(row.pop("summary_json"), {})
    row["suite"] = db.one("SELECT id, name, test_type FROM test_suites WHERE id = ?", [row["suite_id"]]) if row["suite_id"] else None
    row["counts"] = {r["result_status"]: r["n"] for r in db.query(
        "SELECT result_status, COUNT(*) AS n FROM test_results WHERE test_run_id = ? GROUP BY result_status", [rid])}
    return jsonify(row)


@bp.get("/test-runs/<int:rid>/results")
def run_results(rid: int):
    load_owned("test_runs", rid, "project.read")
    where, params = "WHERE tr.test_run_id = ?", [rid]
    if request.args.get("status"):
        where += " AND tr.result_status = ?"
        params.append(request.args["status"])
    return jsonify(db.query(
        "SELECT tr.*, tc.case_key, (SELECT d.id FROM defects d WHERE d.related_test_result_id = tr.id AND d.deleted_at IS NULL LIMIT 1) AS defect_id "
        f"FROM test_results tr LEFT JOIN test_cases tc ON tc.id = tr.test_case_id {where} ORDER BY tr.id LIMIT 5000", params))
