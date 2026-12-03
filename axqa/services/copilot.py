"""AI QA Copilot(명세 11장). AI 는 '제안'만 만들고, 확정은 사람이 한다.

- 모든 결과는 ai_suggestions(PROPOSED)로 저장되며 근거 데이터(sources)를 함께 남긴다.
- ACCEPTED 로 바꾸는 것은 copilot.review 권한을 가진 사람이다. 결함 종료·심각도 확정·배포 승인은
  Copilot 이 절대 수행하지 않는다.
- 유사 결함 검색은 LLM 없이 로컬 텍스트 유사도로 계산한다(AI 기능 비활성화 시에도 동작).
"""
from __future__ import annotations

import hashlib
import json

from .. import db
from ..config import Settings
from . import audit, llm

PROMPT_VERSION = "copilot-2026.12-v1"

SYSTEM = ("당신은 소프트웨어 품질관리(QA) 보조자입니다. 주어진 근거 데이터만 사용하고, 추측은 '가능성'으로 표시하세요. "
          "반드시 요청한 JSON 형식으로만 답하세요. 최종 판정(테스트 통과, 보안 적합, 배포 승인)은 하지 마세요.")


def _bigrams(text: str) -> set[str]:
    t = "".join(ch.lower() for ch in (text or "") if ch.isalnum())
    return {t[i:i + 2] for i in range(len(t) - 1)}


def similar_defects(project_id: int, text: str, exclude_id: int | None = None, limit: int = 5) -> list[dict]:
    target = _bigrams(text)
    if not target:
        return []
    rows = db.query("SELECT id, defect_key, title, description, severity, status, root_cause FROM defects "
                    "WHERE project_id = ? AND deleted_at IS NULL", [project_id])
    scored = []
    for r in rows:
        if r["id"] == exclude_id:
            continue
        other = _bigrams(f"{r['title']} {r['description'] or ''}")
        if not other:
            continue
        sim = len(target & other) / len(target | other)
        if sim >= 0.12:
            scored.append({**{k: r[k] for k in ("id", "defect_key", "title", "severity", "status", "root_cause")},
                           "similarity": round(sim, 3)})
    return sorted(scored, key=lambda x: -x["similarity"])[:limit]


def _save(project: dict, stype: str, entity_type: str, entity_id, content: dict, sources: list, user_id: int,
          llm_result: dict | None, cfg: dict | None, prompt_input: str, error: str | None = None) -> dict:
    sid = db.insert("ai_suggestions", {
        "project_id": project["id"], "suggestion_type": stype, "entity_type": entity_type, "entity_id": entity_id,
        "status": "ERROR" if error else "PROPOSED", "content_json": content, "sources_json": sources,
        "provider": cfg.get("provider") if cfg else None,
        "model_name": (llm_result or {}).get("model") or (cfg or {}).get("model"), "prompt_version": PROMPT_VERSION,
        "masked_items": (llm_result or {}).get("masked_items", 0),
        "tokens_in": (llm_result or {}).get("tokens_in"), "tokens_out": (llm_result or {}).get("tokens_out"),
        "cost": (llm_result or {}).get("cost"),
        "input_sha256": hashlib.sha256(prompt_input.encode()).hexdigest(), "error_message": error,
        "requested_by": user_id, "created_at": db.utcnow(),
    })
    audit.log("COPILOT_SUGGEST", "ai_suggestion", sid, project["id"],
              {"type": stype, "entity": f"{entity_type}:{entity_id}", "model": (cfg or {}).get("model"),
               "masked_items": (llm_result or {}).get("masked_items", 0),
        "tokens_in": (llm_result or {}).get("tokens_in"), "tokens_out": (llm_result or {}).get("tokens_out"),
        "cost": (llm_result or {}).get("cost"), "error": error})
    return get(sid)


def get(sid: int) -> dict:
    row = db.one("SELECT * FROM ai_suggestions WHERE id = ?", [sid])
    row["content"] = db.loads(row.pop("content_json"), {})
    row["sources"] = db.loads(row.pop("sources_json"), [])
    return row


def _ask(settings: Settings, project: dict, prompt: str, purpose: str = "copilot") -> tuple[dict, dict, dict | list | None]:
    cfg = llm.check_allowed(settings, project)
    res = llm.chat(cfg, SYSTEM, prompt, purpose, project["id"])
    return cfg, res, llm.extract_json(res["text"])


def failure_summary(settings: Settings, project: dict, result_row: dict, user_id: int) -> dict:
    prompt = (
        "다음 자동화 테스트 실패 정보를 분석해 JSON 으로 답하세요.\n"
        '형식: {"summary": "한두 문장 요약", "likely_causes": ["원인 후보"], "next_checks": ["확인할 항목"], '
        '"category": "환경|데이터|코드 결함|테스트 스크립트|성능|기타"}\n\n'
        f"테스트: {result_row['case_name']}\n상태: {result_row['result_status']}\n브라우저/환경: {result_row.get('browser')}\n"
        f"오류:\n{(result_row.get('error_summary') or '')[:4000]}"
    )
    sources = [{"type": "test_result", "id": result_row["id"], "run_id": result_row["test_run_id"]}]
    try:
        cfg, res, parsed = _ask(settings, project, prompt)
    except llm.LLMError as exc:
        return _save(project, "FAILURE_SUMMARY", "test_result", result_row["id"], {}, sources, user_id, None, None, prompt, exc.message)
    content = parsed if isinstance(parsed, dict) else {"summary": res["text"][:2000]}
    return _save(project, "FAILURE_SUMMARY", "test_result", result_row["id"], content, sources, user_id, res, cfg, prompt)


def defect_analysis(settings: Settings, project: dict, defect: dict, user_id: int) -> dict:
    similar = similar_defects(project["id"], f"{defect['title']} {defect.get('description') or ''}", defect["id"])
    sources = [{"type": "defect", "id": defect["id"]}] + [{"type": "defect", "id": s["id"], "similarity": s["similarity"]}
                                                            for s in similar]
    prompt = (
        "다음 결함을 분석해 JSON 으로 답하세요. 심각도는 '제안'이며 확정은 담당자가 합니다.\n"
        '형식: {"summary": "요약", "defect_type": "기능|UI|성능|보안|데이터|AI 품질|환경|기타", '
        '"suggested_severity": "CRITICAL|HIGH|MEDIUM|LOW", "severity_reason": "근거", '
        '"root_cause_candidates": ["원인 후보"], "fix_suggestions": ["조치 제안"]}\n\n'
        f"제목: {defect['title']}\n설명: {(defect.get('description') or '')[:3000]}\n"
        f"재현 절차: {(defect.get('reproduction_steps') or '')[:2000]}\n"
        f"유사 결함(참고): {json.dumps(similar, ensure_ascii=False)[:2000]}"
    )
    try:
        cfg, res, parsed = _ask(settings, project, prompt)
    except llm.LLMError as exc:
        content = {"similar_defects": similar}
        return _save(project, "DEFECT_ANALYSIS", "defect", defect["id"], content, sources, user_id, None, None, prompt, exc.message)
    content = parsed if isinstance(parsed, dict) else {"summary": res["text"][:2000]}
    content["similar_defects"] = similar
    return _save(project, "DEFECT_ANALYSIS", "defect", defect["id"], content, sources, user_id, res, cfg, prompt)


def test_case_draft(settings: Settings, project: dict, requirement: dict, user_id: int) -> dict:
    prompt = (
        "다음 요구사항에 대한 테스트 케이스 초안을 작성해 JSON 배열로 답하세요(정상·예외·경계값 포함, 최대 8개).\n"
        '형식: [{"title": "", "precondition": "", "steps": ["단계"], "input_data": "", "expected_result": "", '
        '"priority": "HIGH|MEDIUM|LOW"}]\n\n'
        f"요구사항 ID: {requirement['requirement_key']}\n제목: {requirement['title']}\n"
        f"설명: {(requirement.get('description') or '')[:4000]}"
    )
    sources = [{"type": "requirement", "id": requirement["id"]}]
    try:
        cfg, res, parsed = _ask(settings, project, prompt)
    except llm.LLMError as exc:
        return _save(project, "TEST_CASE_DRAFT", "requirement", requirement["id"], {}, sources, user_id, None, None, prompt, exc.message)
    cases = parsed if isinstance(parsed, list) else (parsed or {}).get("cases") if isinstance(parsed, dict) else None
    content = {"cases": [c for c in (cases or []) if isinstance(c, dict) and c.get("title")][:8]}
    if not content["cases"]:
        content["raw_text"] = res["text"][:4000]
    return _save(project, "TEST_CASE_DRAFT", "requirement", requirement["id"], content, sources, user_id, res, cfg, prompt)


def report_draft(settings: Settings, project: dict, score: dict, user_id: int) -> dict:
    compact = {
        "total_score": score["total_score"], "gate": score["gate_status"], "reasons": score["gate_reasons"],
        "areas": [{k: a[k] for k in ("area_name", "score", "weight")} for a in score["areas"]],
        "metrics": [{k: m[k] for k in ("metric_name", "value", "unit", "status", "mandatory")} for m in score["metrics"]],
    }
    prompt = (
        "다음 품질 측정 결과로 주간 품질 보고서 요약 초안을 작성해 JSON 으로 답하세요. 숫자는 주어진 값만 사용하고 "
        "N/A 항목은 '미측정'으로 표기하세요.\n"
        '형식: {"headline": "", "highlights": [""], "risks": [""], "recommended_actions": [""]}\n\n'
        + json.dumps(compact, ensure_ascii=False)[:6000]
    )
    sources = [{"type": "quality_score", "policy_version": score["policy_version"], "calculated_at": score["calculated_at"]}]
    try:
        cfg, res, parsed = _ask(settings, project, prompt)
    except llm.LLMError as exc:
        return _save(project, "REPORT_DRAFT", "project", project["id"], {}, sources, user_id, None, None, prompt, exc.message)
    content = parsed if isinstance(parsed, dict) else {"headline": res["text"][:3000]}
    return _save(project, "REPORT_DRAFT", "project", project["id"], content, sources, user_id, res, cfg, prompt)


def test_data_candidates(settings: Settings, project: dict, case: dict, user_id: int) -> dict:
    """테스트 데이터 후보(정상·경계·예외·보안 입력) 제안. 실제 개인정보는 만들지 않도록 지시한다."""
    steps = db.loads(case.get("steps_json"), []) if isinstance(case.get("steps_json"), str) else case.get("steps") or []
    prompt = (
        "다음 테스트 케이스에 쓸 테스트 데이터 후보를 JSON 으로 답하세요. 실제 개인정보·실존 인물 정보는 만들지 말고 "
        "가상의 값만 사용하세요.\n"
        '형식: {"data_sets": [{"category": "정상|경계값|예외|보안", "values": {"필드": "값"}, "expected": "기대 결과", "reason": "선정 이유"}]}\n\n'
        f"케이스: {case['title']}\n사전조건: {case.get('precondition') or ''}\n절차: {' → '.join(map(str, steps))}\n"
        f"입력값: {case.get('input_data') or ''}\n기대결과: {case.get('expected_result') or ''}"
    )
    sources = [{"type": "test_case", "id": case["id"]}]
    try:
        cfg, res, parsed = _ask(settings, project, prompt, "test_data")
    except llm.LLMError as exc:
        return _save(project, "TEST_DATA", "test_case", case["id"], {}, sources, user_id, None, None, prompt, exc.message)
    content = parsed if isinstance(parsed, dict) and parsed.get("data_sets") else {"raw_text": res["text"][:4000]}
    return _save(project, "TEST_DATA", "test_case", case["id"], content, sources, user_id, res, cfg, prompt)


def metric_change_explanation(settings: Settings, project: dict, user_id: int) -> dict:
    """최근 두 품질 스냅샷의 지표 변화를 계산하고(규칙), 변화 원인 후보를 AI 가 설명한다."""
    snaps = db.query("SELECT id, metrics_json, calculated_at, policy_version FROM quality_snapshots WHERE project_id = ? "
                     "AND environment_id IS NULL ORDER BY id DESC LIMIT 2", [project["id"]])
    if len(snaps) < 2:
        return _save(project, "METRIC_CHANGE", "project", project["id"], {}, [], user_id, None, None, "",
                     "비교할 품질 스냅샷이 2개 이상 필요합니다.")
    new, old = (db.loads(snaps[0]["metrics_json"], {}), db.loads(snaps[1]["metrics_json"], {}))
    old_m = {m["metric_code"]: m for m in old.get("metrics", [])}
    changes = []
    for m in new.get("metrics", []):
        o = old_m.get(m["metric_code"])
        if not o or (o.get("value") == m.get("value") and o.get("status") == m.get("status")):
            continue
        sources = [x.get("tool_type") for x in ((m.get("source") or {}).get("measurements") or [])]
        changes.append({"metric": m["metric_name"], "before": o.get("value"), "after": m.get("value"),
                        "status_before": o.get("status"), "status_after": m.get("status"), "tools": sources})
    content = {"changes": changes, "comparable": snaps[0]["policy_version"] == snaps[1]["policy_version"],
               "total_before": old.get("total_score"), "total_after": new.get("total_score")}
    srcs = [{"type": "quality_snapshot", "id": snaps[0]["id"]}, {"type": "quality_snapshot", "id": snaps[1]["id"]}]
    if not changes:
        content["summary"] = "두 스냅샷 사이에 지표 변화가 없습니다."
        return _save(project, "METRIC_CHANGE", "project", project["id"], content, srcs, user_id, None, None, "")
    prompt = ("다음 품질 지표 변화의 원인 후보를 설명하세요. 숫자는 주어진 값만 쓰고, 정책 버전이 다르면 직접 비교할 수 없다고 명시하세요.\n"
              '형식: {"summary": "", "explanations": [{"metric": "", "possible_causes": [""], "check": ""}]}\n\n'
              + json.dumps(content, ensure_ascii=False)[:6000])
    try:
        cfg, res, parsed = _ask(settings, project, prompt, "metric_change")
    except llm.LLMError as exc:
        return _save(project, "METRIC_CHANGE", "project", project["id"], content, srcs, user_id, None, None, prompt, exc.message)
    if isinstance(parsed, dict):
        content.update({k: v for k, v in parsed.items() if k in ("summary", "explanations")})
    else:
        content["summary"] = res["text"][:3000]
    return _save(project, "METRIC_CHANGE", "project", project["id"], content, srcs, user_id, res, cfg, prompt)


def risk_review(settings: Settings, project: dict, score: dict, user_id: int) -> dict:
    """품질 위험·누락 항목 점검(규칙 기반 목록 + AI 우선순위 제안)."""
    pid = project["id"]
    findings = {
        "mandatory_not_measured": [m["metric_name"] for m in score["metrics"] if m["mandatory"] and m["status"] == "N/A"],
        "failed_metrics": [m["metric_name"] for m in score["metrics"] if m["status"] == "FAIL"],
        "requirements_without_tests": [r["requirement_key"] for r in db.query(
            "SELECT r.requirement_key FROM requirements r WHERE r.project_id = ? AND r.deleted_at IS NULL AND NOT EXISTS "
            "(SELECT 1 FROM test_cases tc WHERE tc.requirement_id = r.id AND tc.deleted_at IS NULL) LIMIT 50", [pid])],
        "open_critical_defects": [d["defect_key"] for d in db.query(
            "SELECT defect_key FROM defects WHERE project_id = ? AND severity = 'CRITICAL' AND deleted_at IS NULL "
            "AND status NOT IN ('VERIFIED','CLOSED','REJECTED')", [pid])],
        "integrations_not_connected": [i["display_name"] for i in db.query(
            "SELECT display_name FROM tool_integrations WHERE project_id = ? AND deleted_at IS NULL AND enabled = 1 "
            "AND connection_status IN ('ERROR','NOT_CONFIGURED','UNKNOWN')", [pid])],
        "unapproved_datasets": [d["name"] for d in db.query(
            "SELECT name FROM ai_datasets WHERE project_id = ? AND approval_status = 'DRAFT' AND deleted_at IS NULL", [pid])],
    }
    content = {"checks": findings}
    srcs = [{"type": "quality_score", "policy_version": score["policy_version"], "calculated_at": score["calculated_at"]}]
    prompt = ("다음 품질 점검 결과로 위험과 누락 항목을 우선순위대로 정리하세요. 주어진 항목만 근거로 쓰세요.\n"
              '형식: {"summary": "", "risks": [{"item": "", "priority": "HIGH|MEDIUM|LOW", "reason": "", "action": ""}]}\n\n'
              + json.dumps({"gate": score["gate_status"], **findings}, ensure_ascii=False)[:6000])
    try:
        cfg, res, parsed = _ask(settings, project, prompt, "risk_review")
    except llm.LLMError as exc:
        return _save(project, "RISK_REVIEW", "project", pid, content, srcs, user_id, None, None, prompt, exc.message)
    if isinstance(parsed, dict):
        content.update({k: v for k, v in parsed.items() if k in ("summary", "risks")})
    else:
        content["summary"] = res["text"][:3000]
    return _save(project, "RISK_REVIEW", "project", pid, content, srcs, user_id, res, cfg, prompt)


def review(suggestion: dict, accept: bool, user_id: int, options: dict | None = None) -> dict:
    """사람의 검토 결과를 기록한다. 테스트 케이스 초안 승인 시에만 선택된 케이스를 실제로 등록한다."""
    if suggestion["status"] != "PROPOSED":
        raise ValueError("PROPOSED 상태의 제안만 검토할 수 있습니다.")
    created = []
    with db.transaction():
        if accept and suggestion["suggestion_type"] == "TEST_CASE_DRAFT":
            suite_id = (options or {}).get("suite_id")
            suite = db.one("SELECT * FROM test_suites WHERE id = ? AND project_id = ? AND deleted_at IS NULL",
                           [suite_id, suggestion["project_id"]])
            if not suite:
                raise ValueError("등록할 테스트 스위트(suite_id)를 선택하세요.")
            chosen = (options or {}).get("indexes")
            cases = suggestion["content"].get("cases", [])
            for i, c in enumerate(cases):
                if chosen is not None and i not in chosen:
                    continue
                n = (db.scalar("SELECT COUNT(*) FROM test_cases WHERE suite_id = ?", [suite["id"]]) or 0) + 1
                now = db.utcnow()
                created.append(db.insert("test_cases", {
                    "suite_id": suite["id"], "case_key": f"TC-{suite['id']}-{n:04d}", "title": str(c.get("title"))[:300],
                    "precondition": c.get("precondition"), "steps_json": c.get("steps") or [],
                    "input_data": c.get("input_data"), "expected_result": c.get("expected_result"),
                    "priority": c.get("priority") if c.get("priority") in ("CRITICAL", "HIGH", "MEDIUM", "LOW") else "MEDIUM",
                    "requirement_id": suggestion["entity_id"] if suggestion["entity_type"] == "requirement" else None,
                    "created_at": now, "updated_at": now,
                }))
        db.update("ai_suggestions", suggestion["id"], {
            "status": "ACCEPTED" if accept else "REJECTED", "reviewed_by": user_id, "reviewed_at": db.utcnow()})
        audit.log("COPILOT_REVIEW", "ai_suggestion", suggestion["id"], suggestion["project_id"],
                  {"accept": accept, "created_test_cases": created})
    out = get(suggestion["id"])
    out["created_test_case_ids"] = created
    return out
