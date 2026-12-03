"""테스트 설계 API: 화면 설계·업무 흐름·체크리스트·엑셀 산출물 (ADR-0007)."""
from __future__ import annotations

import io
import json

from flask import Blueprint, jsonify, request, send_file

from .. import db
from ..services import audit, checklist_rules, deliverables, design, flow_rules
from .common import ApiError, Body, current_user, load_owned, require_project

bp = Blueprint("design", __name__)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_UPLOAD = 10 * 1024 * 1024


def _design_error(exc: design.DesignError):
    return ApiError(400, exc.code, exc.message, exc.details)


def _xlsx(data: bytes, name: str):
    return send_file(io.BytesIO(data), mimetype=XLSX, as_attachment=True, download_name=name)


def _upload() -> bytes:
    f = request.files.get("file")
    if not f:
        raise ApiError(400, "FILE_REQUIRED", "엑셀 파일(file)을 첨부하세요.")
    data = f.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise ApiError(400, "FILE_TOO_LARGE", "10MB 이하 파일만 올릴 수 있습니다.")
    return data


def _requirement(pid: int, rid):
    if rid and not db.one("SELECT id FROM requirements WHERE id = ? AND project_id = ? AND deleted_at IS NULL", [rid, pid]):
        raise ApiError(400, "VALIDATION_FAILED", "요구사항을 찾을 수 없습니다.", [{"field": "requirement_id", "message": "없음"}])


def _risk_fields(b: Body) -> dict:
    return {"importance": b.int("importance", min_value=1, max_value=5), "change_frequency": b.int("change_frequency", min_value=1, max_value=5)}


# ---------- 화면 ----------
def _element_list(raw) -> list[dict]:
    if not isinstance(raw, list):
        raise ApiError(400, "VALIDATION_FAILED", "elements 는 배열이어야 합니다.")
    if len(raw) > 300:
        raise ApiError(400, "VALIDATION_FAILED", "화면 항목은 300개까지 등록할 수 있습니다.")
    out, keys, errors = [], set(), []
    for i, el in enumerate(raw, 1):
        b = Body(el if isinstance(el, dict) else {})
        item = {
            "element_key": b.str("element_key", required=True, max_len=60), "label": b.str("label", required=True, max_len=100),
            "element_type": b.str("element_type", required=True, choices=list(checklist_rules.ELEMENT_TYPES)),
            "required": b.bool("required"), "readonly": b.bool("readonly"),
            "min_length": b.int("min_length", min_value=0, max_value=100000), "max_length": b.int("max_length", min_value=1, max_value=100000),
            "min_value": b.float("min_value"), "max_value": b.float("max_value"),
            "format": b.str("format", choices=list(checklist_rules.FORMATS)), "pattern": b.str("pattern", max_len=300),
            "options": b.obj("options", []) or [], "default_value": b.str("default_value", max_len=300),
            "action": b.str("action", choices=list(checklist_rules.ACTIONS)), "selector": b.str("selector", max_len=300),
            "description": b.str("description", max_len=1000),
        }
        if item["min_length"] is not None and item["max_length"] is not None and item["min_length"] > item["max_length"]:
            b._err("min_length", "최소 길이가 최대 길이보다 큽니다.")
        if item["min_value"] is not None and item["max_value"] is not None and item["min_value"] > item["max_value"]:
            b._err("min_value", "최솟값이 최댓값보다 큽니다.")
        if item["element_key"] in keys:
            b._err("element_key", "같은 화면에 중복된 항목 ID")
        keys.add(item["element_key"])
        if not isinstance(item["options"], list):
            b._err("options", "배열이어야 합니다.")
        errors += [{**e, "field": f"elements[{i}].{e['field']}"} for e in b.errors]
        out.append(item)
    if errors:
        raise ApiError(400, "VALIDATION_FAILED", "화면 항목을 확인하세요.", errors[:50])
    return out


def _screen_summary(pid: int) -> list[dict]:
    rows = db.query(
        "SELECT s.*, r.requirement_key, (SELECT COUNT(*) FROM ui_elements e WHERE e.screen_id = s.id) AS element_count "
        "FROM ui_screens s LEFT JOIN requirements r ON r.id = s.requirement_id WHERE s.project_id = ? AND s.deleted_at IS NULL "
        "ORDER BY s.screen_code", [pid])
    latest = {c["source_id"]: c for c in design.latest_checklists(pid) if c["source_type"] == "SCREEN"}
    for r in rows:
        r["risk_score"] = checklist_rules.risk_score(r["importance"], r["change_frequency"])
        c = latest.get(r["id"])
        r["checklist"] = {"id": c["id"], "version": c["version"], "source_version": c["source_version"],
                          **design.stats(design.checklist_items(c["id"]))} if c else None
    return rows


@bp.get("/projects/<int:pid>/ui-screens")
def list_screens(pid: int):
    require_project(pid)
    return jsonify(_screen_summary(pid))


@bp.get("/design/catalog")
def design_catalog():
    current_user()
    return jsonify({"element_types": checklist_rules.ELEMENT_TYPES, "formats": checklist_rules.FORMATS, "actions": checklist_rules.ACTIONS,
                    "screen_types": checklist_rules.SCREEN_TYPES, "node_types": flow_rules.NODE_TYPES,
                    "results": design.RESULT_LABELS})


@bp.post("/projects/<int:pid>/ui-screens")
def create_screen(pid: int):
    require_project(pid, "test.manage")
    b = Body()
    data = {"screen_code": b.str("screen_code", max_len=40), "name": b.str("name", required=True, max_len=200),
            "screen_type": b.str("screen_type", default="FORM", choices=list(checklist_rules.SCREEN_TYPES)),
            "menu_path": b.str("menu_path", max_len=300), "url": b.str("url", max_len=500), "description": b.str("description", max_len=4000),
            "requirement_id": b.int("requirement_id"), **_risk_fields(b)}
    raw = b.obj("elements", [])
    b.check()
    _requirement(pid, data["requirement_id"])
    els = _element_list(raw or [])
    data["screen_code"] = data["screen_code"] or design.next_code(pid, "ui_screens", "screen_code", "SCR")
    if db.one("SELECT id FROM ui_screens WHERE project_id = ? AND screen_code = ? AND deleted_at IS NULL", [pid, data["screen_code"]]):
        raise ApiError(409, "DUPLICATE", f"화면 ID {data['screen_code']} 가 이미 있습니다.")
    now = db.utcnow()
    sid = db.insert("ui_screens", {**{k: v for k, v in data.items() if v is not None}, "project_id": pid, "created_by": current_user()["id"],
                                   "created_at": now, "updated_at": now, "version": 0 if els else 1})
    screen = db.one("SELECT * FROM ui_screens WHERE id = ?", [sid])
    if els:
        screen = design.replace_elements(screen, els, current_user()["id"])
    audit.log("UI_SCREEN_CREATE", "ui_screen", sid, pid, {"code": data["screen_code"], "elements": len(els)})
    return jsonify(design.screen_detail(screen)), 201


@bp.post("/projects/<int:pid>/ui-screens/scan")
def scan_screen(pid: int):
    """저장한 화면 HTML(붙여넣기 또는 파일) → 항목 후보. 저장하지 않고 미리보기만 돌려준다."""
    require_project(pid, "test.manage")
    if request.files.get("file"):
        source = _upload().decode("utf-8", "replace")
    else:
        b = Body()
        source = b.str("html", required=True, max_len=2_000_000)
        b.check()
    result = checklist_rules.scan_html(source)
    if not result["elements"]:
        raise ApiError(400, "NO_ELEMENTS_FOUND", "입력 항목(input·select·textarea·button·table)을 찾지 못했습니다.")
    return jsonify(result)


@bp.get("/ui-screens/<int:sid>")
def get_screen(sid: int):
    return jsonify(design.screen_detail(load_owned("ui_screens", sid, "project.read")))


@bp.put("/ui-screens/<int:sid>")
def update_screen(sid: int):
    screen = load_owned("ui_screens", sid, "test.manage")
    b = Body()
    data = {"name": b.str("name", max_len=200), "screen_type": b.str("screen_type", choices=list(checklist_rules.SCREEN_TYPES)),
            "menu_path": b.str("menu_path", max_len=300), "url": b.str("url", max_len=500), "description": b.str("description", max_len=4000),
            "requirement_id": b.int("requirement_id"), **_risk_fields(b)}
    b.check()
    _requirement(screen["project_id"], data["requirement_id"])
    values = {k: v for k, v in data.items() if b.has(k)}
    if values:
        values["updated_at"] = db.utcnow()
        values["version"] = screen["version"] + 1
        db.update("ui_screens", sid, values)
        audit.log("UI_SCREEN_UPDATE", "ui_screen", sid, screen["project_id"], {"fields": sorted(values)})
    return jsonify(design.screen_detail(db.one("SELECT * FROM ui_screens WHERE id = ?", [sid])))


@bp.put("/ui-screens/<int:sid>/elements")
def save_elements(sid: int):
    screen = load_owned("ui_screens", sid, "test.manage")
    b = Body()
    raw = b.obj("elements", None)
    b.check()
    if raw is None:
        raise ApiError(400, "VALIDATION_FAILED", "elements 가 필요합니다.")
    screen = design.replace_elements(screen, _element_list(raw), current_user()["id"])
    return jsonify(design.screen_detail(screen))


@bp.delete("/ui-screens/<int:sid>")
def delete_screen(sid: int):
    screen = load_owned("ui_screens", sid, "test.manage")
    db.update("ui_screens", sid, {"deleted_at": db.utcnow()})
    audit.log("UI_SCREEN_DELETE", "ui_screen", sid, screen["project_id"], {"code": screen["screen_code"]})
    return jsonify({"deleted": True})


@bp.post("/ui-screens/<int:sid>/checklists")
def generate_screen_checklist(sid: int):
    screen = load_owned("ui_screens", sid, "test.manage")
    try:
        cid = design.generate_unit(screen, current_user()["id"])
    except design.DesignError as exc:
        raise _design_error(exc) from None
    return jsonify(_checklist_payload(db.one("SELECT * FROM test_checklists WHERE id = ?", [cid]))), 201


@bp.get("/ui-screens/<int:sid>/playwright")
def playwright_draft(sid: int):
    screen = load_owned("ui_screens", sid, "project.read")
    base = (request.args.get("base_url") or "").strip()[:300]
    text = checklist_rules.playwright_draft(screen, design.elements(sid), base)
    return send_file(io.BytesIO(text.encode("utf-8")), mimetype="text/plain; charset=utf-8", as_attachment=True,
                     download_name=f"{screen['screen_code']}.spec.ts")


@bp.get("/projects/<int:pid>/ui-screens/export")
def export_screens(pid: int):
    require_project(pid)
    data, name = deliverables.screens_xlsx(pid)
    audit.log("DELIVERABLE_EXPORT", "project", pid, pid, {"type": "SCREEN_DEFINITION"})
    return _xlsx(data, name)


@bp.post("/projects/<int:pid>/ui-screens/import")
def import_screens(pid: int):
    require_project(pid, "test.manage")
    try:
        return jsonify(deliverables.import_screens(pid, _upload(), current_user()["id"]))
    except design.DesignError as exc:
        raise _design_error(exc) from None


# ---------- 업무 흐름 ----------
def _diagram(raw) -> dict:
    if not isinstance(raw, dict):
        raise ApiError(400, "VALIDATION_FAILED", "diagram 은 객체여야 합니다.")
    if len(json.dumps(raw)) > 1_000_000:
        raise ApiError(400, "VALIDATION_FAILED", "흐름도가 너무 큽니다.")
    return raw


@bp.get("/projects/<int:pid>/business-flows")
def list_flows(pid: int):
    require_project(pid)
    rows = db.query("SELECT f.id, f.flow_code, f.name, f.description, f.importance, f.change_frequency, f.version, f.updated_at, "
                    "f.requirement_id, r.requirement_key, f.diagram_json FROM business_flows f LEFT JOIN requirements r ON r.id = f.requirement_id "
                    "WHERE f.project_id = ? AND f.deleted_at IS NULL ORDER BY f.flow_code", [pid])
    latest = {c["source_id"]: c for c in design.latest_checklists(pid) if c["source_type"] == "FLOW"}
    for r in rows:
        d = flow_rules.normalize(json.loads(r.pop("diagram_json") or "{}"))
        issues = flow_rules.validate(d)
        r.update({"node_count": len(d["nodes"]), "edge_count": len(d["edges"]),
                  "errors": sum(1 for i in issues if i["level"] == "ERROR"), "warnings": sum(1 for i in issues if i["level"] == "WARN"),
                  "risk_score": checklist_rules.risk_score(r["importance"], r["change_frequency"])})
        c = latest.get(r["id"])
        r["checklist"] = {"id": c["id"], "version": c["version"], "source_version": c["source_version"],
                          **design.stats(design.checklist_items(c["id"]))} if c else None
    return jsonify(rows)


@bp.post("/projects/<int:pid>/business-flows")
def create_flow(pid: int):
    require_project(pid, "test.manage")
    b = Body()
    data = {"flow_code": b.str("flow_code", max_len=40), "name": b.str("name", required=True, max_len=200),
            "description": b.str("description", max_len=4000), "requirement_id": b.int("requirement_id"), **_risk_fields(b)}
    raw = b.obj("diagram", None)
    b.check()
    _requirement(pid, data["requirement_id"])
    data["flow_code"] = data["flow_code"] or design.next_code(pid, "business_flows", "flow_code", "BF")
    if db.one("SELECT id FROM business_flows WHERE project_id = ? AND flow_code = ? AND deleted_at IS NULL", [pid, data["flow_code"]]):
        raise ApiError(409, "DUPLICATE", f"흐름 ID {data['flow_code']} 가 이미 있습니다.")
    diagram = flow_rules.normalize(_diagram(raw)) if raw is not None else {
        "lanes": [{"id": "L1", "name": "사용자"}, {"id": "L2", "name": "담당자"}, {"id": "L3", "name": "시스템"}],
        "nodes": [{"id": "n1", "type": "START", "label": "시작", "lane": "L1", "x": 140, "y": 55},
                  {"id": "n2", "type": "END", "label": "종료", "lane": "L1", "x": 900, "y": 55}], "edges": []}
    now = db.utcnow()
    fid = db.insert("business_flows", {**{k: v for k, v in data.items() if v is not None}, "project_id": pid,
                                       "diagram_json": json.dumps(flow_rules.normalize(diagram), ensure_ascii=False),
                                       "created_by": current_user()["id"], "created_at": now, "updated_at": now})
    audit.log("BUSINESS_FLOW_CREATE", "business_flow", fid, pid, {"code": data["flow_code"]})
    return jsonify(design.flow_detail(db.one("SELECT * FROM business_flows WHERE id = ?", [fid]))), 201


@bp.get("/business-flows/<int:fid>")
def get_flow(fid: int):
    return jsonify(design.flow_detail(load_owned("business_flows", fid, "project.read")))


@bp.put("/business-flows/<int:fid>")
def update_flow(fid: int):
    flow = load_owned("business_flows", fid, "test.manage")
    b = Body()
    data = {"name": b.str("name", max_len=200), "description": b.str("description", max_len=4000),
            "requirement_id": b.int("requirement_id"), **_risk_fields(b)}
    raw = b.obj("diagram", None)
    b.check()
    _requirement(flow["project_id"], data["requirement_id"])
    values = {k: v for k, v in data.items() if b.has(k)}
    if values:
        values.update({"updated_at": db.utcnow(), "version": flow["version"] + 1})
        db.update("business_flows", fid, values)
        audit.log("BUSINESS_FLOW_UPDATE", "business_flow", fid, flow["project_id"], {"fields": sorted(values)})
        flow = db.one("SELECT * FROM business_flows WHERE id = ?", [fid])
    if raw is not None:
        flow = design.save_diagram(flow, _diagram(raw))
    return jsonify(design.flow_detail(flow))


@bp.post("/business-flows/<int:fid>/validate")
def validate_flow(fid: int):
    flow = load_owned("business_flows", fid, "project.read")
    b = Body()
    raw = b.obj("diagram", None)
    b.check()
    d = flow_rules.normalize(_diagram(raw) if raw is not None else json.loads(flow["diagram_json"]))
    issues = flow_rules.validate(d)
    paths, truncated = ([], False) if any(i["level"] == "ERROR" for i in issues) else flow_rules.enumerate_paths(d)
    return jsonify({"issues": issues, "path_count": len(paths), "truncated": truncated,
                    "paths": [flow_rules.describe_path(d, p)[0] for p in paths[:30]]})


@bp.delete("/business-flows/<int:fid>")
def delete_flow(fid: int):
    flow = load_owned("business_flows", fid, "test.manage")
    db.update("business_flows", fid, {"deleted_at": db.utcnow()})
    audit.log("BUSINESS_FLOW_DELETE", "business_flow", fid, flow["project_id"], {"code": flow["flow_code"]})
    return jsonify({"deleted": True})


@bp.post("/business-flows/<int:fid>/checklists")
def generate_flow_checklist(fid: int):
    flow = load_owned("business_flows", fid, "test.manage")
    try:
        cid = design.generate_integration(flow, current_user()["id"])
    except design.DesignError as exc:
        raise _design_error(exc) from None
    return jsonify(_checklist_payload(db.one("SELECT * FROM test_checklists WHERE id = ?", [cid]))), 201


@bp.get("/projects/<int:pid>/business-flows/export")
def export_flows(pid: int):
    require_project(pid)
    data, name = deliverables.flows_xlsx(pid)
    audit.log("DELIVERABLE_EXPORT", "project", pid, pid, {"type": "FLOW_DEFINITION"})
    return _xlsx(data, name)


# ---------- 체크리스트 ----------
def _source(c: dict) -> dict:
    if c["source_type"] == "SCREEN":
        s = db.one("SELECT id, screen_code AS code, name, version FROM ui_screens WHERE id = ?", [c["source_id"]])
    else:
        s = db.one("SELECT id, flow_code AS code, name, version FROM business_flows WHERE id = ?", [c["source_id"]])
    return {**(s or {}), "type": c["source_type"], "outdated": bool(s and s["version"] != c["source_version"])}


def _checklist_payload(c: dict, with_items: bool = True) -> dict:
    items = design.checklist_items(c["id"])
    latest = db.scalar("SELECT MAX(version) FROM test_checklists WHERE source_type = ? AND source_id = ? AND deleted_at IS NULL",
                       [c["source_type"], c["source_id"]])
    out = {**c, "notes": json.loads(c.pop("notes_json", None) or "[]"), "stats": design.stats(items), "source": _source(c),
           "is_latest": c["version"] == latest}
    if with_items:
        out["items"] = items
    return out


@bp.get("/projects/<int:pid>/checklists")
def list_checklists(pid: int):
    require_project(pid)
    kind = request.args.get("kind")
    if request.args.get("all"):
        rows = db.query("SELECT * FROM test_checklists WHERE project_id = ? AND deleted_at IS NULL ORDER BY kind, title, version DESC", [pid])
    else:
        rows = design.latest_checklists(pid)
    if kind in ("UNIT", "INTEGRATION"):
        rows = [r for r in rows if r["kind"] == kind]
    return jsonify([_checklist_payload(r, with_items=False) for r in rows])


@bp.get("/checklists/<int:cid>")
def get_checklist(cid: int):
    return jsonify(_checklist_payload(load_owned("test_checklists", cid, "project.read")))


def _item(iid: int, perm: str) -> tuple[dict, dict]:
    item = db.one("SELECT * FROM test_checklist_items WHERE id = ?", [iid])
    if not item:
        raise ApiError(404, "NOT_FOUND", "항목을 찾을 수 없습니다.")
    return item, load_owned("test_checklists", item["checklist_id"], perm)


@bp.patch("/checklist-items/<int:iid>")
def update_item(iid: int):
    item, checklist = _item(iid, "test.execute")
    b = Body()
    data = {"result": b.str("result", choices=design.RESULTS), "note": b.str("note", max_len=2000), "tester": b.str("tester", max_len=100),
            "defect_id": b.int("defect_id")}
    edit = {"check_item": b.str("check_item", max_len=1000), "test_data": b.str("test_data", max_len=2000),
            "expected_result": b.str("expected_result", max_len=2000), "priority": b.str("priority", choices=design.PRIORITIES),
            "steps": b.str("steps", max_len=4000), "precondition": b.str("precondition", max_len=2000)}
    b.check()
    if data["defect_id"] and not db.one("SELECT id FROM defects WHERE id = ? AND project_id = ?", [data["defect_id"], checklist["project_id"]]):
        raise ApiError(400, "VALIDATION_FAILED", "결함을 찾을 수 없습니다.")
    values = {k: v for k, v in data.items() if b.has(k)}
    edits = {k: v for k, v in edit.items() if b.has(k)}
    if edits:  # 내용 수정은 설계 권한
        load_owned("test_checklists", checklist["id"], "test.manage")
        values.update(edits)
    if not values:
        raise ApiError(400, "VALIDATION_FAILED", "변경할 값이 없습니다.")
    return jsonify(design.update_item(item, checklist, values, current_user()))


@bp.post("/checklists/<int:cid>/bulk-result")
def bulk_result(cid: int):
    checklist = load_owned("test_checklists", cid, "test.execute")
    b = Body()
    result = b.str("result", required=True, choices=design.RESULTS)
    ids = b.obj("item_ids", [])
    b.check()
    items = {i["id"]: i for i in db.query("SELECT * FROM test_checklist_items WHERE checklist_id = ?", [cid])}
    n = 0
    user = current_user()
    for iid in ids or []:
        if iid in items and items[iid]["result"] != result:
            design.update_item(items[iid], checklist, {"result": result}, user)
            n += 1
    return jsonify({"updated": n})


@bp.post("/checklists/<int:cid>/items")
def add_item(cid: int):
    checklist = load_owned("test_checklists", cid, "test.manage")
    b = Body()
    values = {"category": b.str("category", max_len=50), "target": b.str("target", max_len=200),
              "check_item": b.str("check_item", required=True, max_len=1000), "precondition": b.str("precondition", max_len=2000),
              "steps": b.str("steps", max_len=4000), "test_data": b.str("test_data", max_len=2000),
              "expected_result": b.str("expected_result", max_len=2000), "priority": b.str("priority", choices=design.PRIORITIES)}
    b.check()
    return jsonify(design.add_manual_item(checklist, values)), 201


@bp.delete("/checklist-items/<int:iid>")
def delete_item(iid: int):
    item, checklist = _item(iid, "test.manage")
    if item["origin"] != "MANUAL":
        raise ApiError(400, "GENERATED_ITEM", "자동 생성 항목은 삭제하지 않습니다. 해당없음(NA)으로 표시하세요.")
    db.execute("DELETE FROM test_checklist_items WHERE id = ?", [iid])
    audit.log("CHECKLIST_ITEM_DELETE", "test_checklist_item", iid, checklist["project_id"], {"code": item["item_code"]})
    design.record_metrics(checklist["project_id"])
    return jsonify({"deleted": True})


@bp.get("/checklists/<int:cid>/export")
def export_checklist(cid: int):
    checklist = load_owned("test_checklists", cid, "project.read")
    data, name = deliverables.checklist_xlsx(checklist)
    audit.log("DELIVERABLE_EXPORT", "test_checklist", cid, checklist["project_id"], {"type": checklist["kind"]})
    return _xlsx(data, name)


@bp.get("/projects/<int:pid>/checklists/export")
def export_bundle(pid: int):
    require_project(pid)
    kind = request.args.get("kind", "UNIT")
    if kind not in ("UNIT", "INTEGRATION"):
        raise ApiError(400, "VALIDATION_FAILED", "kind 는 UNIT 또는 INTEGRATION")
    data, name = deliverables.checklists_bundle_xlsx(pid, kind)
    audit.log("DELIVERABLE_EXPORT", "project", pid, pid, {"type": f"{kind}_BUNDLE"})
    return _xlsx(data, name)


@bp.post("/checklists/<int:cid>/import")
def import_results(cid: int):
    checklist = load_owned("test_checklists", cid, "test.execute")
    try:
        return jsonify(deliverables.import_checklist_results(checklist, _upload(), current_user()))
    except design.DesignError as exc:
        raise _design_error(exc) from None


@bp.post("/checklists/<int:cid>/to-test-cases")
def to_test_cases(cid: int):
    checklist = load_owned("test_checklists", cid, "test.manage")
    return jsonify(design.to_test_cases(checklist, current_user()["id"]))
