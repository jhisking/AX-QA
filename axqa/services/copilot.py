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
        "input_sha256": hashlib.sha256(prompt_input.encode()).hexdigest(), "error_message": error,
        "requested_by": user_id, "created_at": db.utcnow(),
    })
    audit.log("COPILOT_SUGGEST", "ai_suggestion", sid, project["id"],
              {"type": stype, "entity": f"{entity_type}:{entity_id}", "model": (cfg or {}).get("model"),
               "masked_items": (llm_result or {}).get("masked_items", 0), "error": error})
    return get(sid)


def get(sid: int) -> dict:
    row = db.one("SELECT * FROM ai_suggestions WHERE id = ?", [sid])
    row["content"] = db.loads(row.pop("content_json"), {})
    row["sources"] = db.loads(row.pop("sources_json"), [])
    return row


def _ask(settings: Settings, project: dict, prompt: str) -> tuple[dict, dict, dict | list | None]:
    cfg = llm.check_allowed(settings, project)
    res = llm.chat(cfg, SYSTEM, prompt)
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
