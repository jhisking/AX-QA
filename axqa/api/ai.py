"""AI 평가 데이터셋·평가 실행·결과·비교 API와 AI Copilot API (명세 5장, 11장)."""
from __future__ import annotations

import csv
import io
import json

from flask import Blueprint, current_app, jsonify, request

from .. import db
from ..security.masking import contains_pii
from ..services import audit, copilot, policies, scoring
from .common import ApiError, Body, current_user, load_owned, require_project

bp = Blueprint("ai", __name__)

CATEGORIES = ["LLM", "RAG", "AGENT", "SECURITY"]
STAGES = ["DEV", "VALIDATION", "PROD"]
RISK = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]


def _settings():
    return current_app.extensions["axqa_settings"]


# ---------- 데이터셋 ----------
@bp.get("/projects/<int:pid>/ai-datasets")
def list_datasets(pid: int):
    require_project(pid)
    return jsonify(db.query(
        "SELECT d.*, u.display_name AS owner_name, (SELECT COUNT(*) FROM ai_dataset_cases c WHERE c.dataset_id = d.id) AS case_count, "
        "(SELECT COUNT(*) FROM ai_dataset_cases c WHERE c.dataset_id = d.id AND c.pii_flag = 1) AS pii_cases "
        "FROM ai_datasets d LEFT JOIN users u ON u.id = d.owner_id WHERE d.project_id = ? AND d.deleted_at IS NULL "
        "ORDER BY d.name, d.version DESC", [pid]))


@bp.post("/projects/<int:pid>/ai-datasets")
def create_dataset(pid: int):
    require_project(pid, "ai.manage")
    user = current_user()
    b = Body()
    data = {
        "name": b.str("name", required=True, max_len=200), "category": b.str("category", default="LLM", choices=CATEGORIES),
        "stage": b.str("stage", default="DEV", choices=STAGES), "description": b.str("description", max_len=4000),
    }
    b.check()
    now = db.utcnow()
    did = db.insert("ai_datasets", {**data, "project_id": pid, "version": 1, "owner_id": user["id"],
                                    "created_at": now, "updated_at": now})
    audit.log("AI_DATASET_CREATE", "ai_dataset", did, pid, after=data)
    return jsonify(db.one("SELECT * FROM ai_datasets WHERE id = ?", [did])), 201


@bp.get("/ai-datasets/<int:did>")
def get_dataset(did: int):
    row = load_owned("ai_datasets", did, "project.read")
    cases = db.query("SELECT * FROM ai_dataset_cases WHERE dataset_id = ? ORDER BY case_key", [did])
    for c in cases:
        c["input"] = db.loads(c.pop("input_json"), c.get("input_json"))
        c["expected_sources"] = db.loads(c.pop("expected_sources_json"), [])
        c["tags"] = db.loads(c.pop("tags_json"), [])
        c["pii_flag"] = bool(c["pii_flag"])
    row["cases"] = cases
    row["versions"] = db.query("SELECT id, version, approval_status, created_at FROM ai_datasets WHERE project_id = ? AND name = ? "
                               "AND deleted_at IS NULL ORDER BY version DESC", [row["project_id"], row["name"]])
    return jsonify(row)


def _case_values(c: dict) -> dict:
    question = c.get("input") if c.get("input") is not None else c.get("question")
    if question in (None, ""):
        raise ApiError(400, "VALIDATION_FAILED", "input(question) 이 필요합니다.")
    text_blob = json.dumps([question, c.get("expected_output"), c.get("reference_context")], ensure_ascii=False)
    risk = (c.get("risk_level") or "MEDIUM").upper()
    tags = c.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    sources = c.get("expected_sources") or []
    if isinstance(sources, str):
        sources = [s.strip() for s in sources.split(",") if s.strip()]
    return {
        "input_json": question if isinstance(question, (dict, list)) else json.dumps(str(question)[:8000], ensure_ascii=False),
        "expected_output": (c.get("expected_output") or c.get("expected_answer") or None),
        "reference_context": c.get("reference_context") or None, "expected_sources_json": sources,
        "risk_level": risk if risk in RISK else "MEDIUM", "tags_json": tags,
        "pii_flag": contains_pii(text_blob),  # 테스트 데이터의 개인정보 혼입 경고(명세 5.2)
    }


def _require_draft(row: dict) -> None:
    if row["approval_status"] != "DRAFT":
        raise ApiError(400, "INVALID_STATE", "승인된 데이터셋은 수정할 수 없습니다. 새 버전을 만드세요.")


@bp.post("/ai-datasets/<int:did>/cases")
def add_cases(did: int):
    """단건({case_key, input, ...}) 또는 다건({cases: [...]}) 등록."""
    row = load_owned("ai_datasets", did, "ai.manage")
    _require_draft(row)
    body = request.get_json(silent=True) or {}
    items = body.get("cases") if isinstance(body.get("cases"), list) else [body]
    return jsonify(_insert_cases(row, items)), 201


def _insert_cases(row: dict, items: list) -> dict:
    created, pii = 0, 0
    now = db.utcnow()
    with db.transaction():
        for i, c in enumerate(items):
            if not isinstance(c, dict):
                raise ApiError(400, "VALIDATION_FAILED", f"{i}번째 항목이 객체가 아닙니다.")
            values = _case_values(c)
            key = str(c.get("case_key") or "").strip() or f"Q-{(db.scalar('SELECT COUNT(*) FROM ai_dataset_cases WHERE dataset_id = ?', [row['id']]) or 0) + 1:04d}"
            if db.one("SELECT id FROM ai_dataset_cases WHERE dataset_id = ? AND case_key = ?", [row["id"], key]):
                raise ApiError(409, "DUPLICATE", f"이미 있는 케이스: {key}")
            db.insert("ai_dataset_cases", {**values, "dataset_id": row["id"], "case_key": key[:100], "created_at": now, "updated_at": now})
            created += 1
            pii += 1 if values["pii_flag"] else 0
        db.update("ai_datasets", row["id"], {"updated_at": now})
        audit.log("AI_DATASET_CASES_ADD", "ai_dataset", row["id"], row["project_id"], {"created": created, "pii_flagged": pii})
    return {"created": created, "pii_flagged": pii}


@bp.post("/ai-datasets/<int:did>/cases/import")
def import_dataset_cases(did: int):
    """JSON(배열) 또는 CSV(case_key,input,expected_output,reference_context,expected_sources,risk_level,tags) 가져오기."""
    row = load_owned("ai_datasets", did, "ai.manage")
    _require_draft(row)
    f = request.files.get("file")
    if not f or not f.filename:
        raise ApiError(400, "VALIDATION_FAILED", "파일을 선택하세요.")
    raw = f.read().decode("utf-8-sig", errors="replace")
    if f.filename.lower().endswith(".json"):
        try:
            items = json.loads(raw)
        except ValueError:
            raise ApiError(400, "VALIDATION_FAILED", "JSON 형식이 아닙니다.") from None
        if isinstance(items, dict):
            items = items.get("cases", [])
    elif f.filename.lower().endswith(".csv"):
        items = list(csv.DictReader(io.StringIO(raw)))
    else:
        raise ApiError(400, "VALIDATION_FAILED", "JSON 또는 CSV 파일만 가져올 수 있습니다.")
    return jsonify(_insert_cases(row, items)), 201


@bp.delete("/ai-dataset-cases/<int:cid>")
def delete_dataset_case(cid: int):
    c = db.one("SELECT * FROM ai_dataset_cases WHERE id = ?", [cid])
    if not c:
        raise ApiError(404, "NOT_FOUND", "케이스를 찾을 수 없습니다.")
    row = load_owned("ai_datasets", c["dataset_id"], "ai.manage")
    _require_draft(row)
    db.execute("DELETE FROM ai_dataset_cases WHERE id = ?", [cid])
    audit.log("AI_DATASET_CASE_DELETE", "ai_dataset", row["id"], row["project_id"], {"case_key": c["case_key"]})
    return jsonify({"ok": True})


@bp.post("/ai-datasets/<int:did>/approve")
def approve_dataset(did: int):
    row = load_owned("ai_datasets", did, "ai.approve")
    _require_draft(row)
    if not db.scalar("SELECT COUNT(*) FROM ai_dataset_cases WHERE dataset_id = ?", [did]):
        raise ApiError(400, "VALIDATION_FAILED", "케이스가 없는 데이터셋은 승인할 수 없습니다.")
    pii = db.scalar("SELECT COUNT(*) FROM ai_dataset_cases WHERE dataset_id = ? AND pii_flag = 1", [did])
    if pii and not (request.get_json(silent=True) or {}).get("acknowledge_pii"):
        raise ApiError(400, "PII_DETECTED", f"개인정보 패턴이 의심되는 케이스 {pii}건이 있습니다. 제거하거나 확인(acknowledge_pii) 후 승인하세요.")
    user = current_user()
    db.update("ai_datasets", did, {"approval_status": "APPROVED", "approved_by": user["id"], "updated_at": db.utcnow()})
    audit.log("AI_DATASET_APPROVE", "ai_dataset", did, row["project_id"], {"version": row["version"], "pii_ack": bool(pii)})
    return get_dataset(did)


@bp.post("/ai-datasets/<int:did>/new-version")
def new_dataset_version(did: int):
    row = load_owned("ai_datasets", did, "ai.manage")
    user = current_user()
    now = db.utcnow()
    with db.transaction():
        version = (db.scalar("SELECT MAX(version) FROM ai_datasets WHERE project_id = ? AND name = ?",
                             [row["project_id"], row["name"]]) or 0) + 1
        new_id = db.insert("ai_datasets", {
            "project_id": row["project_id"], "name": row["name"], "version": version, "category": row["category"],
            "stage": row["stage"], "description": row["description"], "owner_id": user["id"], "parent_dataset_id": did,
            "created_at": now, "updated_at": now,
        })
        db.execute(
            "INSERT INTO ai_dataset_cases (dataset_id, case_key, input_json, expected_output, reference_context, "
            "expected_sources_json, risk_level, tags_json, pii_flag, created_at, updated_at) "
            "SELECT ?, case_key, input_json, expected_output, reference_context, expected_sources_json, risk_level, tags_json, "
            "pii_flag, ?, ? FROM ai_dataset_cases WHERE dataset_id = ?", [new_id, now, now, did])
        audit.log("AI_DATASET_VERSION", "ai_dataset", new_id, row["project_id"], {"from": did, "version": version})
    return get_dataset(new_id)


@bp.get("/ai-datasets/<int:did>/export")
def export_dataset(did: int):
    """promptfoo tests 형식과 표준 JSON 으로 내보내 평가 도구에서 그대로 사용할 수 있게 한다."""
    row = load_owned("ai_datasets", did, "project.read")
    fmt = request.args.get("format", "json")
    cases = db.query("SELECT * FROM ai_dataset_cases WHERE dataset_id = ? ORDER BY case_key", [did])
    if fmt == "promptfoo":
        tests = []
        for c in cases:
            question = db.loads(c["input_json"], c["input_json"])
            t = {"description": c["case_key"], "vars": {"question": question,
                                                         "context": c["reference_context"] or ""}}
            if c["expected_output"]:
                t["vars"]["expected"] = c["expected_output"]
            tests.append(t)
        return jsonify({"dataset": row["name"], "version": row["version"], "tests": tests})
    return jsonify({"dataset": row["name"], "version": row["version"], "cases": [
        {"case_key": c["case_key"], "input": db.loads(c["input_json"], c["input_json"]),
         "expected_output": c["expected_output"], "reference_context": c["reference_context"],
         "expected_sources": db.loads(c["expected_sources_json"], []), "risk_level": c["risk_level"],
         "tags": db.loads(c["tags_json"], [])} for c in cases]})


# ---------- 평가 실행·결과 ----------
@bp.get("/projects/<int:pid>/ai-evaluations")
def list_evaluations(pid: int):
    require_project(pid)
    rows = db.query(
        "SELECT e.id, e.evaluator, e.evaluator_version, e.model_provider, e.model_name, e.model_version, e.prompt_version, "
        "e.judge_model, e.status, e.completed_at, e.job_id, d.name AS dataset_name, e.dataset_version, t.display_name AS integration_name, "
        "(SELECT COUNT(DISTINCT case_key) FROM ai_evaluation_results r WHERE r.evaluation_id = e.id) AS cases "
        "FROM ai_evaluations e LEFT JOIN ai_datasets d ON d.id = e.dataset_id "
        "LEFT JOIN tool_integrations t ON t.id = e.tool_integration_id WHERE e.project_id = ? ORDER BY e.id DESC LIMIT 200", [pid])
    for r in rows:
        r["measurements"] = db.query("SELECT metric_code, value, numerator, denominator FROM measurements "
                                     "WHERE source_type = 'AI_EVALUATION' AND source_id = ?", [r["id"]])
    return jsonify(rows)


@bp.post("/ai-evaluations")
def start_evaluation():
    """AI 평가 실행: integration_id 의 도구로 실행(run) 작업을 등록한다."""
    from .integrations import submit_tool_job
    from ..integrations import registry
    b = Body()
    iid = b.int("integration_id", required=True)
    b.check()
    row = load_owned("tool_integrations", iid, "ai.execute")
    adapter = registry.get(row["tool_type"])
    if adapter.result_kind != "AI" or "run" not in adapter.capabilities:
        raise ApiError(400, "UNSUPPORTED", "AI 평가 실행을 지원하는 도구 연계가 아닙니다(Promptfoo, DeepEval).")
    return jsonify(submit_tool_job(row, "TOOL_RUN", b)), 202


@bp.get("/ai-evaluations/<int:eid>")
def get_evaluation(eid: int):
    row = load_owned("ai_evaluations", eid, "project.read")
    row["summary"] = db.loads(row.pop("summary_json"), {})
    row["metrics"] = db.query(
        "SELECT metric_code, COUNT(*) AS n, AVG(score) AS avg_score, SUM(passed = 1) AS passed, SUM(passed = 0) AS failed, "
        "scoring_method FROM ai_evaluation_results WHERE evaluation_id = ? GROUP BY metric_code, scoring_method", [eid])
    row["measurements"] = db.query("SELECT * FROM measurements WHERE source_type = 'AI_EVALUATION' AND source_id = ?", [eid])
    return jsonify(row)


@bp.get("/ai-evaluations/<int:eid>/results")
def evaluation_results(eid: int):
    load_owned("ai_evaluations", eid, "project.read")
    return jsonify(db.query("SELECT * FROM ai_evaluation_results WHERE evaluation_id = ? ORDER BY case_key, metric_code "
                            "LIMIT 10000", [eid]))


@bp.get("/ai-evaluations/compare")
def compare():
    """두 평가의 지표별 평균·케이스별 통과 변화 비교(모델·프롬프트·데이터셋 버전 비교)."""
    a = load_owned("ai_evaluations", int(request.args.get("a", 0)), "project.read")
    b = load_owned("ai_evaluations", int(request.args.get("b", 0)), "project.read")
    if a["project_id"] != b["project_id"]:
        raise ApiError(400, "VALIDATION_FAILED", "같은 프로젝트의 평가만 비교할 수 있습니다.")

    def metrics(eid):
        return {r["metric_code"]: r for r in db.query(
            "SELECT metric_code, AVG(score) AS avg_score, COUNT(*) AS n, SUM(passed = 1) AS passed FROM ai_evaluation_results "
            "WHERE evaluation_id = ? GROUP BY metric_code", [eid])}

    def cases(eid):
        return {r["case_key"]: bool(r["ok"]) for r in db.query(
            "SELECT case_key, MIN(COALESCE(passed, 1)) AS ok FROM ai_evaluation_results WHERE evaluation_id = ? GROUP BY case_key", [eid])}

    ma, mb = metrics(a["id"]), metrics(b["id"])
    ca, cb = cases(a["id"]), cases(b["id"])
    rows = []
    for code in sorted(set(ma) | set(mb)):
        va = ma.get(code, {}).get("avg_score")
        vb = mb.get(code, {}).get("avg_score")
        rows.append({"metric_code": code, "a": va, "b": vb, "delta": (vb - va) if va is not None and vb is not None else None,
                     "n_a": ma.get(code, {}).get("n"), "n_b": mb.get(code, {}).get("n")})
    changed = [{"case_key": k, "a": ca.get(k), "b": cb.get(k)} for k in sorted(set(ca) | set(cb)) if ca.get(k) != cb.get(k)]
    comparable = (a["dataset_id"] == b["dataset_id"] and a["dataset_version"] == b["dataset_version"])

    def meta(e):
        return {k: e[k] for k in ("id", "evaluator", "evaluator_version", "model_name", "model_version", "prompt_version",
                                  "judge_model", "dataset_id", "dataset_version", "completed_at")}
    return jsonify({"a": meta(a), "b": meta(b), "metrics": rows, "changed_cases": changed,
                    "comparable": comparable,
                    "note": None if comparable else "데이터셋 또는 버전이 달라 점수를 직접 비교할 수 없습니다(명세 5.3.1)."})


# ---------- Copilot ----------
def _project_for(pid: int, perm: str = "copilot.use") -> dict:
    return require_project(pid, perm)


@bp.post("/copilot/failure-summary")
def copilot_failure():
    b = Body()
    rid = b.int("test_result_id", required=True)
    b.check()
    row = db.one("SELECT tr.*, r.project_id FROM test_results tr JOIN test_runs r ON r.id = tr.test_run_id WHERE tr.id = ?", [rid])
    if not row:
        raise ApiError(404, "NOT_FOUND", "테스트 결과를 찾을 수 없습니다.")
    project = _project_for(row["project_id"])
    return jsonify(copilot.failure_summary(_settings(), project, row, current_user()["id"])), 201


@bp.post("/copilot/defect-analysis")
def copilot_defect():
    b = Body()
    did = b.int("defect_id", required=True)
    b.check()
    defect = load_owned("defects", did, "copilot.use")
    project = _project_for(defect["project_id"])
    return jsonify(copilot.defect_analysis(_settings(), project, defect, current_user()["id"])), 201


@bp.post("/copilot/test-case-draft")
def copilot_cases():
    b = Body()
    rid = b.int("requirement_id", required=True)
    b.check()
    req = load_owned("requirements", rid, "copilot.use")
    project = _project_for(req["project_id"])
    return jsonify(copilot.test_case_draft(_settings(), project, req, current_user()["id"])), 201


@bp.post("/copilot/report-draft")
def copilot_report():
    b = Body()
    pid = b.int("project_id", required=True)
    b.check()
    project = _project_for(pid)
    policy = policies.active_policy(pid)
    if not policy:
        raise ApiError(400, "NO_POLICY", "활성 품질 정책이 없습니다.")
    score = scoring.calculate(policy, pid)
    return jsonify(copilot.report_draft(_settings(), project, score, current_user()["id"])), 201


@bp.post("/copilot/test-data")
def copilot_test_data():
    b = Body()
    cid = b.int("test_case_id", required=True)
    b.check()
    row = db.one("SELECT c.*, s.project_id FROM test_cases c JOIN test_suites s ON s.id = c.suite_id WHERE c.id = ? "
                 "AND c.deleted_at IS NULL", [cid])
    if not row:
        raise ApiError(404, "NOT_FOUND", "테스트 케이스를 찾을 수 없습니다.")
    project = _project_for(row["project_id"])
    return jsonify(copilot.test_data_candidates(_settings(), project, row, current_user()["id"])), 201


@bp.post("/copilot/metric-change")
def copilot_metric_change():
    b = Body()
    pid = b.int("project_id", required=True)
    b.check()
    project = _project_for(pid)
    return jsonify(copilot.metric_change_explanation(_settings(), project, current_user()["id"])), 201


@bp.post("/copilot/risk-review")
def copilot_risk_review():
    b = Body()
    pid = b.int("project_id", required=True)
    b.check()
    project = _project_for(pid)
    policy = policies.active_policy(pid)
    if not policy:
        raise ApiError(400, "NO_POLICY", "활성 품질 정책이 없습니다.")
    return jsonify(copilot.risk_review(_settings(), project, scoring.calculate(policy, pid), current_user()["id"])), 201


@bp.get("/projects/<int:pid>/similar-defects")
def similar(pid: int):
    require_project(pid)
    return jsonify(copilot.similar_defects(pid, request.args.get("q", "")[:2000], None, 10))


@bp.get("/projects/<int:pid>/suggestions")
def list_suggestions(pid: int):
    require_project(pid)
    rows = db.query("SELECT s.id FROM ai_suggestions s WHERE s.project_id = ? ORDER BY s.id DESC LIMIT 100", [pid])
    return jsonify([copilot.get(r["id"]) for r in rows])


@bp.post("/suggestions/<int:sid>/review")
def review(sid: int):
    row = load_owned("ai_suggestions", sid, "copilot.review")
    b = Body()
    accept = b.bool("accept")
    options = {"suite_id": b.int("suite_id"), "indexes": b.obj("indexes")}
    b.check()
    try:
        return jsonify(copilot.review(copilot.get(row["id"]), accept, current_user()["id"], options))
    except ValueError as exc:
        raise ApiError(400, "INVALID_OPERATION", str(exc)) from None
