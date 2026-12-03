"""내장 LLM 트레이스 (LangSmith 대체 자체 기능, ADR-0007).

- 애플리케이션이 실행 단위(run)를 보내면(tools/axqa_trace.py SDK 또는 REST) trace_id 로 묶어 실행 트리를 보여준다.
- 입력·출력 원문은 프로젝트 설정 trace_masking(기본 켬)에 따라 개인정보를 마스킹해 저장하고, 보존기간(trace_retention_days,
  기본 30일)이 지나면 정리 작업이 지운다.
- 사람 피드백(점수·의견), 트레이스 → AI 평가 데이터셋 케이스 추가, 기간 요약 → 품질 지표(AI 오류율·P95·질문당 토큰/비용).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from .. import db
from ..security import masking
from . import audit, ingest

RUN_TYPES = ["llm", "chain", "tool", "retriever", "embedding", "prompt", "parser", "agent"]
MAX_RUNS_PER_BATCH = 500
MAX_TEXT = 100_000


class TraceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _ts(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, tz=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z") if dt else None


def _dump(value, mask: bool) -> tuple[str | None, int]:
    if value is None:
        return None, 0
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    count = 0
    if mask:
        r = masking.mask(text)
        text, count = r.text, r.total
    return text[:MAX_TEXT], count


def project_settings(project_id: int) -> dict:
    p = db.one("SELECT settings_json FROM projects WHERE id = ?", [project_id])
    s = json.loads((p or {}).get("settings_json") or "{}")
    return {"trace_masking": s.get("trace_masking", True), "trace_retention_days": int(s.get("trace_retention_days") or 30)}


def ingest_runs(project_id: int, runs: list) -> dict:
    """run 목록 저장. 같은 run_id 가 다시 오면 끝난 정보(출력·종료시각·오류)로 갱신한다(시작/종료 두 번 보내는 SDK 대응)."""
    if not isinstance(runs, list) or not runs:
        raise TraceError("NO_RUNS", "runs 배열이 비어 있습니다.")
    if len(runs) > MAX_RUNS_PER_BATCH:
        raise TraceError("TOO_MANY", f"한 번에 {MAX_RUNS_PER_BATCH}개까지 보낼 수 있습니다.")
    cfg = project_settings(project_id)
    created = updated = 0
    errors: list[str] = []
    now = db.utcnow()
    with db.transaction():
        for i, r in enumerate(runs):
            if not isinstance(r, dict) or not r.get("id") or not r.get("trace_id"):
                errors.append(f"{i}: id·trace_id 필요")
                continue
            start, end = _ts(r.get("start_time")), _ts(r.get("end_time"))
            if not start:
                errors.append(f"{i}: start_time 형식 오류")
                continue
            inputs, m1 = _dump(r.get("inputs"), cfg["trace_masking"])
            outputs, m2 = _dump(r.get("outputs"), cfg["trace_masking"])
            err, m3 = _dump(r.get("error"), cfg["trace_masking"])
            usage = r.get("usage") or {}
            run_type = str(r.get("run_type") or "chain").lower()
            values = {
                "trace_id": str(r["trace_id"])[:64], "parent_run_id": str(r["parent_run_id"])[:64] if r.get("parent_run_id") else None,
                "name": str(r.get("name") or run_type)[:200], "run_type": run_type if run_type in RUN_TYPES else "chain",
                "status": "ERROR" if r.get("error") or str(r.get("status") or "").upper() == "ERROR" else "SUCCESS",
                "inputs_json": inputs, "outputs_json": outputs, "error": err, "start_time": _iso(start), "end_time": _iso(end),
                "latency_ms": round((end - start).total_seconds() * 1000, 2) if end else None,
                "tokens_in": usage.get("prompt_tokens", usage.get("input_tokens")),
                "tokens_out": usage.get("completion_tokens", usage.get("output_tokens")),
                "cost": r.get("cost"), "model": str(r["model"])[:100] if r.get("model") else None,
                "session_id": str(r["session_id"])[:100] if r.get("session_id") else None,
                "tags_json": json.dumps([str(t)[:50] for t in (r.get("tags") or [])][:20], ensure_ascii=False),
                "metadata_json": json.dumps(r.get("metadata") or {}, ensure_ascii=False, default=str)[:10_000],
                "masked_items": m1 + m2 + m3,
            }
            row = db.one("SELECT id FROM trace_runs WHERE project_id = ? AND run_id = ?", [project_id, str(r["id"])[:64]])
            if row:
                db.update("trace_runs", row["id"], {k: v for k, v in values.items() if v is not None or k in ("error",)})
                updated += 1
            else:
                db.insert("trace_runs", {**values, "project_id": project_id, "run_id": str(r["id"])[:64], "created_at": now})
                created += 1
    return {"created": created, "updated": updated, "errors": errors[:50]}


def list_traces(project_id: int, *, status=None, name=None, session=None, hours=None, limit=100) -> list[dict]:
    where, params = ["r.project_id = ?", "r.parent_run_id IS NULL"], [project_id]
    if name:
        where.append("r.name LIKE ?")
        params.append(f"%{name}%")
    if session:
        where.append("r.session_id = ?")
        params.append(session)
    if hours:
        where.append("r.start_time >= ?")
        params.append(_iso(datetime.now(timezone.utc) - timedelta(hours=hours)))
    rows = db.query(
        "SELECT r.trace_id, r.run_id, r.name, r.run_type, r.start_time, r.latency_ms, r.session_id, r.model, r.tags_json, "
        "(SELECT COUNT(*) FROM trace_runs x WHERE x.project_id = r.project_id AND x.trace_id = r.trace_id) AS run_count, "
        "(SELECT COUNT(*) FROM trace_runs x WHERE x.project_id = r.project_id AND x.trace_id = r.trace_id AND x.status = 'ERROR') AS error_count, "
        "(SELECT SUM(COALESCE(x.tokens_in,0) + COALESCE(x.tokens_out,0)) FROM trace_runs x WHERE x.project_id = r.project_id AND x.trace_id = r.trace_id) AS tokens, "
        "(SELECT SUM(x.cost) FROM trace_runs x WHERE x.project_id = r.project_id AND x.trace_id = r.trace_id) AS cost, "
        "(SELECT AVG(f.score) FROM trace_feedback f WHERE f.project_id = r.project_id AND f.trace_id = r.trace_id) AS feedback_avg, "
        "(SELECT COUNT(*) FROM trace_feedback f WHERE f.project_id = r.project_id AND f.trace_id = r.trace_id) AS feedback_count "
        f"FROM trace_runs r WHERE {' AND '.join(where)} ORDER BY r.start_time DESC LIMIT ?", [*params, min(int(limit), 500)])
    for r in rows:
        r["status"] = "ERROR" if r["error_count"] else "SUCCESS"
        r["tags"] = json.loads(r.pop("tags_json") or "[]")
    if status in ("ERROR", "SUCCESS"):
        rows = [r for r in rows if r["status"] == status]
    return rows


def trace_detail(project_id: int, trace_id: str) -> dict:
    runs = db.query("SELECT * FROM trace_runs WHERE project_id = ? AND trace_id = ? ORDER BY start_time, id", [project_id, trace_id])
    if not runs:
        raise TraceError("NOT_FOUND", "트레이스가 없습니다.")
    for r in runs:
        r["tags"] = json.loads(r.pop("tags_json") or "[]")
        r["metadata"] = json.loads(r.pop("metadata_json") or "{}")
    ids = {r["run_id"] for r in runs}
    by_parent: dict = {}
    for r in runs:
        by_parent.setdefault(r["parent_run_id"] if r["parent_run_id"] in ids else None, []).append(r)

    def build(parent, depth):
        out = []
        for r in by_parent.get(parent, []):
            out.append({**r, "depth": depth})
            out.extend(build(r["run_id"], depth + 1))
        return out
    feedback = db.query("SELECT f.*, u.display_name AS user_name FROM trace_feedback f LEFT JOIN users u ON u.id = f.user_id "
                        "WHERE f.project_id = ? AND f.trace_id = ? ORDER BY f.id", [project_id, trace_id])
    root = by_parent.get(None, [runs[0]])[0]
    return {"trace_id": trace_id, "root": root, "runs": build(None, 0), "feedback": feedback,
            "summary": {"runs": len(runs), "errors": sum(1 for r in runs if r["status"] == "ERROR"),
                        "tokens": sum((r["tokens_in"] or 0) + (r["tokens_out"] or 0) for r in runs),
                        "cost": round(sum(r["cost"] or 0 for r in runs), 6), "latency_ms": root.get("latency_ms")}}


def add_feedback(project_id: int, trace_id: str, values: dict, user_id: int) -> dict:
    trace_detail(project_id, trace_id)
    fid = db.insert("trace_feedback", {"project_id": project_id, "trace_id": trace_id, "run_id": values.get("run_id"),
                                       "key": values["key"], "score": values.get("score"), "comment": values.get("comment"),
                                       "user_id": user_id, "created_at": db.utcnow()})
    audit.log("TRACE_FEEDBACK", "trace", trace_id, project_id, {"key": values["key"], "score": values.get("score")})
    return db.one("SELECT * FROM trace_feedback WHERE id = ?", [fid])


def to_dataset(project_id: int, trace_id: str, dataset: dict, expected_output: str | None, user_id: int) -> dict:
    """트레이스의 최상위 입력을 평가 데이터셋 케이스로 추가(기대 답변은 사람이 확인해 입력하거나 실제 출력 사용)."""
    if dataset["approval_status"] != "DRAFT":
        raise TraceError("DATASET_LOCKED", "승인된 데이터셋은 수정할 수 없습니다. 새 버전(DRAFT)을 만드세요.")
    det = trace_detail(project_id, trace_id)
    root = det["root"]
    try:
        inputs = json.loads(root.get("inputs_json") or "null")
    except ValueError:
        inputs = root.get("inputs_json")
    if expected_output is None:
        try:
            out = json.loads(root.get("outputs_json") or "null")
        except ValueError:
            out = root.get("outputs_json")
        expected_output = out if isinstance(out, str) else (json.dumps(out, ensure_ascii=False) if out is not None else None)
    retrieved = [r for r in det["runs"] if r["run_type"] == "retriever"]
    context = "\n".join((r.get("outputs_json") or "")[:2000] for r in retrieved) or None
    key = f"trace-{trace_id[:12]}"
    if db.one("SELECT id FROM ai_dataset_cases WHERE dataset_id = ? AND case_key = ?", [dataset["id"], key]):
        raise TraceError("DUPLICATE", "이 트레이스는 이미 데이터셋에 추가되었습니다.")
    now = db.utcnow()
    input_obj = inputs if isinstance(inputs, dict) else {"input": inputs}
    pii = masking.contains_pii(json.dumps(input_obj, ensure_ascii=False)) or masking.contains_pii(expected_output)
    cid = db.insert("ai_dataset_cases", {"dataset_id": dataset["id"], "case_key": key,
                                         "input_json": json.dumps(input_obj, ensure_ascii=False), "expected_output": expected_output,
                                         "reference_context": context, "tags_json": json.dumps(["from-trace"]),
                                         "pii_flag": 1 if pii else 0, "created_at": now, "updated_at": now})
    db.update("ai_datasets", dataset["id"], {"updated_at": now})
    audit.log("TRACE_TO_DATASET", "ai_dataset", dataset["id"], project_id, {"trace_id": trace_id, "case_id": cid})
    return {"case_id": cid, "case_key": key, "pii_flag": bool(pii)}


def summarize(project_id: int, hours: int = 24) -> dict:
    """기간 내 트레이스 → 측정값(AI_ERROR_RATE, AI_LATENCY_P95_MS, AI_TOKENS_PER_QUERY, AI_COST_PER_QUERY). 그룹 = 내장 트레이스."""
    since = _iso(datetime.now(timezone.utc) - timedelta(hours=hours))
    runs = db.query("SELECT * FROM trace_runs WHERE project_id = ? AND start_time >= ?", [project_id, since])
    if not runs:
        return {"runs": 0, "measurements": []}
    roots = [r for r in runs if not r["parent_run_id"]]
    errors = sum(1 for r in runs if r["status"] == "ERROR")
    group = "builtin-trace"
    out = []

    def emit(code, value, num=None, den=None, formula=None):
        ingest.emit(project_id, code, value, group_key=group, source_type="TRACE", numerator=num, denominator=den, formula=formula)
        out.append({"metric_code": code, "value": value, "numerator": num, "denominator": den})
    emit("AI_ERROR_RATE", round(errors * 100.0 / len(runs), 4), errors, len(runs), f"내장 트레이스 최근 {hours}시간 ERROR run ÷ 전체 run × 100")
    lat = sorted(r["latency_ms"] for r in roots if r["latency_ms"] is not None)
    if lat:
        emit("AI_LATENCY_P95_MS", round(lat[max(0, -(-95 * len(lat) // 100) - 1)], 2),
             formula=f"내장 트레이스 최근 {hours}시간 최상위 run 지연 P95(nearest-rank, n={len(lat)})")
    if roots:
        by_trace: dict = {}
        for r in runs:
            agg = by_trace.setdefault(r["trace_id"], [0, 0.0])
            agg[0] += (r["tokens_in"] or 0) + (r["tokens_out"] or 0)
            agg[1] += r["cost"] or 0
        tokens = sum(v[0] for v in by_trace.values())
        if tokens:
            emit("AI_TOKENS_PER_QUERY", round(tokens / len(by_trace), 2), tokens, len(by_trace), "내장 트레이스 트레이스당 토큰 합 평균")
        cost = sum(v[1] for v in by_trace.values())
        if cost:
            emit("AI_COST_PER_QUERY", round(cost / len(by_trace), 6), round(cost, 6), len(by_trace), "내장 트레이스 트레이스당 비용 합 평균")
    audit.log("TRACE_SUMMARIZE", "project", project_id, project_id, {"hours": hours, "runs": len(runs)})
    return {"runs": len(runs), "traces": len({r["trace_id"] for r in runs}), "measurements": out}


def purge_expired() -> int:
    total = 0
    for p in db.query("SELECT id FROM projects WHERE deleted_at IS NULL"):
        days = project_settings(p["id"])["trace_retention_days"]
        cutoff = _iso(datetime.now(timezone.utc) - timedelta(days=days))
        total += db.execute("DELETE FROM trace_runs WHERE project_id = ? AND start_time < ?", [p["id"], cutoff])
        db.execute("DELETE FROM trace_feedback WHERE project_id = ? AND created_at < ? AND trace_id NOT IN "
                   "(SELECT trace_id FROM trace_runs WHERE project_id = ?)", [p["id"], cutoff, p["id"]])
    return total
