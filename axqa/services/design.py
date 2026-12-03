"""테스트 설계: 화면 설계(화면 모델)·업무 흐름·단위/통합 테스트 체크리스트 (ADR-0007).

- 화면·흐름 모델은 프로젝트 소속이며 바뀔 때마다 version 이 오른다.
- 체크리스트는 모델의 특정 버전에서 규칙으로 생성한 결과물이다. 다시 생성하면 새 버전이 되고,
  이전 버전에서 같은 항목(분류·대상·확인 내용·테스트 데이터)의 수행 결과와 수동 추가 항목은 이어받는다.
- 체크리스트 결과는 품질 지표(UNIT/INTEGRATION_CHECKLIST_PASS_RATE, CHECKLIST_EXEC_RATE)로 반영된다.
"""
from __future__ import annotations

import json

from .. import db
from . import audit, checklist_rules, flow_rules, ingest

RESULTS = ["NOT_RUN", "PASS", "FAIL", "BLOCKED", "NA"]
RESULT_LABELS = {"NOT_RUN": "미수행", "PASS": "통과", "FAIL": "실패", "BLOCKED": "차단", "NA": "해당없음"}
PRIORITIES = ["HIGH", "MEDIUM", "LOW"]
ELEMENT_COLUMNS = ["sort", "element_key", "label", "element_type", "required", "readonly", "min_length", "max_length", "min_value",
                   "max_value", "format", "pattern", "options_json", "default_value", "action", "selector", "description"]


# ---------- 화면 ----------
def elements(screen_id: int) -> list[dict]:
    rows = db.query("SELECT * FROM ui_elements WHERE screen_id = ? ORDER BY sort, id", [screen_id])
    for r in rows:
        r["options"] = json.loads(r.get("options_json") or "[]")
    return rows


def screen_detail(screen: dict) -> dict:
    out = dict(screen)
    out["elements"] = elements(screen["id"])
    out["risk_score"] = checklist_rules.risk_score(screen["importance"], screen["change_frequency"])
    out["checklists"] = db.query("SELECT id, version, source_version, created_at, title FROM test_checklists WHERE source_type = 'SCREEN' "
                                 "AND source_id = ? AND deleted_at IS NULL ORDER BY version DESC", [screen["id"]])
    return out


def _element_row(screen_id: int, el: dict, sort: int) -> dict:
    now = db.utcnow()
    opts = el.get("options")
    if opts is None:
        opts = json.loads(el.get("options_json") or "[]")
    row = {k: el.get(k) for k in ELEMENT_COLUMNS if k not in ("options_json", "sort")}
    row.update({"screen_id": screen_id, "sort": sort, "options_json": json.dumps([str(x) for x in opts][:200], ensure_ascii=False),
                "required": 1 if el.get("required") else 0, "readonly": 1 if el.get("readonly") else 0,
                "created_at": now, "updated_at": now})
    return row


def replace_elements(screen: dict, items: list[dict], user_id: int) -> dict:
    """항목 전체를 교체(화면 편집기 저장 단위). 화면 version 을 올린다."""
    with db.transaction():
        db.execute("DELETE FROM ui_elements WHERE screen_id = ?", [screen["id"]])
        for i, el in enumerate(items, 1):
            db.insert("ui_elements", _element_row(screen["id"], el, i * 10))
        db.update("ui_screens", screen["id"], {"version": screen["version"] + 1, "updated_at": db.utcnow()})
    audit.log("UI_SCREEN_ELEMENTS_SAVE", "ui_screen", screen["id"], screen["project_id"], {"elements": len(items), "version": screen["version"] + 1})
    return db.one("SELECT * FROM ui_screens WHERE id = ?", [screen["id"]])


def next_code(project_id: int, table: str, column: str, prefix: str) -> str:
    rows = db.query(f"SELECT {column} AS c FROM {table} WHERE project_id = ? AND deleted_at IS NULL", [project_id])
    used = {r["c"] for r in rows}
    n = len(rows) + 1
    while f"{prefix}-{n:03d}" in used:
        n += 1
    return f"{prefix}-{n:03d}"


# ---------- 흐름 ----------
def flow_detail(flow: dict) -> dict:
    out = dict(flow)
    out["diagram"] = flow_rules.normalize(json.loads(flow.get("diagram_json") or "{}"))
    out.pop("diagram_json", None)
    out["issues"] = flow_rules.validate(out["diagram"])
    out["risk_score"] = checklist_rules.risk_score(flow["importance"], flow["change_frequency"])
    out["checklists"] = db.query("SELECT id, version, source_version, created_at, title FROM test_checklists WHERE source_type = 'FLOW' "
                                 "AND source_id = ? AND deleted_at IS NULL ORDER BY version DESC", [flow["id"]])
    return out


def save_diagram(flow: dict, diagram: dict) -> dict:
    d = flow_rules.normalize(diagram)
    db.update("business_flows", flow["id"], {"diagram_json": json.dumps(d, ensure_ascii=False), "version": flow["version"] + 1,
                                             "updated_at": db.utcnow()})
    audit.log("BUSINESS_FLOW_SAVE", "business_flow", flow["id"], flow["project_id"],
              {"nodes": len(d["nodes"]), "edges": len(d["edges"]), "version": flow["version"] + 1})
    return db.one("SELECT * FROM business_flows WHERE id = ?", [flow["id"]])


# ---------- 체크리스트 ----------
class DesignError(Exception):
    def __init__(self, code: str, message: str, details=None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details


def _carry_key(it: dict) -> tuple:
    return (it.get("category"), it.get("target"), it.get("check_item"), it.get("test_data"))


def _create_checklist(project_id: int, kind: str, source_type: str, source: dict, code: str, title: str, items: list[dict],
                      generator: str, notes: list[str], user_id: int) -> int:
    prev = db.one("SELECT * FROM test_checklists WHERE source_type = ? AND source_id = ? AND deleted_at IS NULL ORDER BY version DESC LIMIT 1",
                  [source_type, source["id"]])
    carried = {}
    manual = []
    if prev:
        for it in db.query("SELECT * FROM test_checklist_items WHERE checklist_id = ? ORDER BY seq", [prev["id"]]):
            if it["origin"] == "MANUAL":
                manual.append(it)
            else:
                carried[_carry_key(it)] = it
    now = db.utcnow()
    prefix = "UT" if kind == "UNIT" else "IT"
    with db.transaction():
        cid = db.insert("test_checklists", {
            "project_id": project_id, "kind": kind, "source_type": source_type, "source_id": source["id"],
            "source_version": source["version"], "title": title, "version": (prev["version"] + 1) if prev else 1,
            "generator_version": generator, "notes_json": json.dumps(notes, ensure_ascii=False), "created_by": user_id,
            "created_at": now, "updated_at": now})
        seq = 0
        for it in items:
            seq += 1
            old = carried.get(_carry_key(it), {})
            db.insert("test_checklist_items", {
                "checklist_id": cid, "seq": seq, "item_code": f"{prefix}-{code}-{seq:03d}", "category": it["category"],
                "target": it.get("target"), "check_item": it["check_item"], "precondition": it.get("precondition"),
                "steps": it.get("steps"), "test_data": it.get("test_data"), "expected_result": it.get("expected_result"),
                "priority": it.get("priority") or "MEDIUM", "origin": "GENERATED", "result": old.get("result") or "NOT_RUN",
                "tester": old.get("tester"), "tested_at": old.get("tested_at"), "defect_id": old.get("defect_id"), "note": old.get("note"),
                "created_at": now, "updated_at": now})
        for it in manual:
            seq += 1
            db.insert("test_checklist_items", {
                **{k: it[k] for k in ("category", "target", "check_item", "precondition", "steps", "test_data", "expected_result", "priority",
                                      "result", "tester", "tested_at", "defect_id", "note")},
                "checklist_id": cid, "seq": seq, "item_code": f"{prefix}-{code}-M{seq:03d}", "origin": "MANUAL",
                "created_at": now, "updated_at": now})
    audit.log("CHECKLIST_GENERATE", "test_checklist", cid, project_id,
              {"kind": kind, "source": f"{source_type}:{source['id']}", "source_version": source["version"], "items": seq,
               "carried_results": sum(1 for k in carried if k in {_carry_key(i) for i in items}), "generator": generator})
    record_metrics(project_id)
    return cid


def generate_unit(screen: dict, user_id: int) -> int:
    els = elements(screen["id"])
    if not els:
        raise DesignError("NO_ELEMENTS", "화면 항목이 없습니다. 항목을 먼저 등록하세요.")
    items = checklist_rules.generate_unit_checklist(screen, els)
    return _create_checklist(screen["project_id"], "UNIT", "SCREEN", screen, screen["screen_code"],
                             f"단위테스트 체크리스트 — {screen['screen_code']} {screen['name']}", items,
                             checklist_rules.GENERATOR_VERSION, [], user_id)


def generate_integration(flow: dict, user_id: int) -> int:
    d = flow_rules.normalize(json.loads(flow.get("diagram_json") or "{}"))
    errors = [i for i in flow_rules.validate(d) if i["level"] == "ERROR"]
    if errors:
        raise DesignError("FLOW_INVALID", "업무 흐름에 오류가 있어 체크리스트를 만들 수 없습니다.", errors)
    ids = [n["screen_id"] for n in d["nodes"] if n.get("screen_id")]
    screens = {}
    if ids:
        marks = ",".join("?" * len(ids))
        screens = {s["id"]: s for s in db.query(f"SELECT * FROM ui_screens WHERE project_id = ? AND id IN ({marks})",
                                                 [flow["project_id"], *ids])}
    items, notes = flow_rules.generate_integration_checklist(flow, d, screens)
    return _create_checklist(flow["project_id"], "INTEGRATION", "FLOW", flow, flow["flow_code"],
                             f"통합테스트 체크리스트 — {flow['flow_code']} {flow['name']}", items,
                             flow_rules.GENERATOR_VERSION, notes, user_id)


def checklist_items(checklist_id: int) -> list[dict]:
    return db.query("SELECT i.*, d.defect_key FROM test_checklist_items i LEFT JOIN defects d ON d.id = i.defect_id "
                    "WHERE i.checklist_id = ? ORDER BY i.seq", [checklist_id])


def stats(items: list[dict]) -> dict:
    counts = {r: 0 for r in RESULTS}
    for it in items:
        counts[it["result"]] = counts.get(it["result"], 0) + 1
    applicable = len(items) - counts["NA"]
    executed = counts["PASS"] + counts["FAIL"] + counts["BLOCKED"]
    return {"total": len(items), **counts,
            "exec_rate": round(executed * 100 / applicable, 1) if applicable else None,
            "pass_rate": round(counts["PASS"] * 100 / executed, 1) if executed else None}


def latest_checklists(project_id: int) -> list[dict]:
    return db.query(
        "SELECT c.* FROM test_checklists c WHERE c.project_id = ? AND c.deleted_at IS NULL AND c.version = "
        "(SELECT MAX(version) FROM test_checklists c2 WHERE c2.source_type = c.source_type AND c2.source_id = c.source_id "
        "AND c2.deleted_at IS NULL) ORDER BY c.kind, c.title", [project_id])


def record_metrics(project_id: int) -> None:
    """최신 체크리스트들의 결과 → 측정값(그룹 = 화면/흐름). 결과가 없으면 남기지 않는다(N/A 유지)."""
    for c in latest_checklists(project_id):
        s = stats(checklist_items(c["id"]))
        group = f"checklist:{c['source_type']}:{c['source_id']}"
        executed = s["PASS"] + s["FAIL"] + s["BLOCKED"]
        applicable = s["total"] - s["NA"]
        if applicable:
            prev = db.one("SELECT numerator, denominator FROM measurements WHERE project_id = ? AND metric_code = 'CHECKLIST_EXEC_RATE' "
                          "AND group_key = ? ORDER BY id DESC LIMIT 1", [project_id, group])
            if not prev or (prev["numerator"], prev["denominator"]) != (executed, applicable):
                ingest.emit(project_id, "CHECKLIST_EXEC_RATE", executed * 100.0 / applicable, group_key=group, source_type="CHECKLIST",
                            source_id=c["id"], numerator=executed, denominator=applicable)
        if executed:
            code = "UNIT_CHECKLIST_PASS_RATE" if c["kind"] == "UNIT" else "INTEGRATION_CHECKLIST_PASS_RATE"
            prev = db.one("SELECT numerator, denominator FROM measurements WHERE project_id = ? AND metric_code = ? AND group_key = ? "
                          "ORDER BY id DESC LIMIT 1", [project_id, code, group])
            if not prev or (prev["numerator"], prev["denominator"]) != (s["PASS"], executed):
                ingest.emit(project_id, code, s["PASS"] * 100.0 / executed, group_key=group, source_type="CHECKLIST", source_id=c["id"],
                            numerator=s["PASS"], denominator=executed)


def update_item(item: dict, checklist: dict, values: dict, user: dict) -> dict:
    data = {k: v for k, v in values.items() if v is not None or k in ("note", "defect_id")}
    if "result" in data and data["result"] != item["result"]:
        data["tested_at"] = db.utcnow() if data["result"] != "NOT_RUN" else None
        data.setdefault("tester", user.get("display_name") or user.get("username") if data["result"] != "NOT_RUN" else None)
        if data["result"] == "NOT_RUN":
            data["tester"] = None
    data["updated_at"] = db.utcnow()
    db.update("test_checklist_items", item["id"], data)
    audit.log("CHECKLIST_ITEM_UPDATE", "test_checklist_item", item["id"], checklist["project_id"],
              {k: data.get(k) for k in ("result", "defect_id") if k in data})
    record_metrics(checklist["project_id"])
    return db.one("SELECT * FROM test_checklist_items WHERE id = ?", [item["id"]])


def add_manual_item(checklist: dict, values: dict) -> dict:
    seq = (db.scalar("SELECT MAX(seq) FROM test_checklist_items WHERE checklist_id = ?", [checklist["id"]]) or 0) + 1
    prefix = "UT" if checklist["kind"] == "UNIT" else "IT"
    src = db.one("SELECT screen_code AS c FROM ui_screens WHERE id = ?" if checklist["source_type"] == "SCREEN"
                 else "SELECT flow_code AS c FROM business_flows WHERE id = ?", [checklist["source_id"]])
    now = db.utcnow()
    iid = db.insert("test_checklist_items", {
        "checklist_id": checklist["id"], "seq": seq, "item_code": f"{prefix}-{src['c']}-M{seq:03d}", "origin": "MANUAL",
        "category": values.get("category") or "추가 항목", "target": values.get("target"), "check_item": values["check_item"],
        "precondition": values.get("precondition"), "steps": values.get("steps"), "test_data": values.get("test_data"),
        "expected_result": values.get("expected_result"), "priority": values.get("priority") or "MEDIUM", "result": "NOT_RUN",
        "created_at": now, "updated_at": now})
    audit.log("CHECKLIST_ITEM_ADD", "test_checklist_item", iid, checklist["project_id"], {"checklist_id": checklist["id"]})
    return db.one("SELECT * FROM test_checklist_items WHERE id = ?", [iid])


def to_test_cases(checklist: dict, user_id: int) -> dict:
    """체크리스트 → 테스트 스위트·케이스(케이스 키 = 항목 ID, 같은 키는 갱신). 이후 실행·결과 관리는 테스트 관리 기능을 쓴다."""
    if checklist["source_type"] == "SCREEN":
        src = db.one("SELECT * FROM ui_screens WHERE id = ?", [checklist["source_id"]])
        suite_name, test_type = f"[단위] {src['screen_code']} {src['name']}", "UI"
    else:
        src = db.one("SELECT * FROM business_flows WHERE id = ?", [checklist["source_id"]])
        suite_name, test_type = f"[통합] {src['flow_code']} {src['name']}", "INTEGRATION"
    now = db.utcnow()
    suite = db.one("SELECT * FROM test_suites WHERE project_id = ? AND name = ? AND deleted_at IS NULL", [checklist["project_id"], suite_name])
    if not suite:
        sid = db.insert("test_suites", {"project_id": checklist["project_id"], "name": suite_name, "test_type": test_type,
                                        "description": f"{checklist['title']} v{checklist['version']} 에서 생성", "created_at": now,
                                        "updated_at": now})
        suite = db.one("SELECT * FROM test_suites WHERE id = ?", [sid])
    created = updated = 0
    pri = {"HIGH": "HIGH", "MEDIUM": "MEDIUM", "LOW": "LOW"}
    for it in checklist_items(checklist["id"]):
        steps = [s for s in (it.get("steps") or "").split("\n") if s.strip()]
        values = {"title": it["check_item"][:300], "precondition": it.get("precondition"),
                  "steps_json": json.dumps(steps, ensure_ascii=False), "input_data": it.get("test_data"),
                  "expected_result": it.get("expected_result"), "priority": pri.get(it["priority"], "MEDIUM"),
                  "mandatory": 1 if it["priority"] == "HIGH" else 0, "requirement_id": src.get("requirement_id"), "updated_at": now}
        existing = db.one("SELECT id FROM test_cases WHERE suite_id = ? AND case_key = ? AND deleted_at IS NULL", [suite["id"], it["item_code"]])
        if existing:
            db.update("test_cases", existing["id"], values)
            updated += 1
        else:
            db.insert("test_cases", {**values, "suite_id": suite["id"], "case_key": it["item_code"], "automation_type": "MANUAL",
                                     "created_at": now})
            created += 1
    audit.log("CHECKLIST_TO_TESTCASES", "test_checklist", checklist["id"], checklist["project_id"],
              {"suite_id": suite["id"], "created": created, "updated": updated})
    return {"suite_id": suite["id"], "suite_name": suite_name, "created": created, "updated": updated}
