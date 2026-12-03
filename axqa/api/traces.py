"""내장 LLM 트레이스 API (LangSmith 대체, ADR-0007). 수집은 프로젝트 API 토큰으로도 가능하다(ai.execute)."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from .. import db
from ..services import traces
from .common import ApiError, Body, current_user, load_owned, require_project

bp = Blueprint("traces", __name__)


def _err(exc: traces.TraceError):
    return ApiError(404 if exc.code == "NOT_FOUND" else 400, exc.code, exc.message)


@bp.post("/projects/<int:pid>/traces")
def ingest(pid: int):
    require_project(pid, "ai.execute")
    b = Body()
    runs = b.obj("runs", None)
    b.check()
    try:
        return jsonify(traces.ingest_runs(pid, runs)), 202
    except traces.TraceError as exc:
        raise _err(exc) from None


@bp.get("/projects/<int:pid>/traces")
def list_traces(pid: int):
    require_project(pid)
    hours = request.args.get("hours", type=int)
    return jsonify(traces.list_traces(pid, status=request.args.get("status"), name=request.args.get("name"),
                                      session=request.args.get("session"), hours=hours, limit=request.args.get("limit", 100, type=int)))


@bp.get("/projects/<int:pid>/traces/<trace_id>")
def get_trace(pid: int, trace_id: str):
    require_project(pid)
    try:
        return jsonify(traces.trace_detail(pid, trace_id))
    except traces.TraceError as exc:
        raise _err(exc) from None


@bp.post("/projects/<int:pid>/traces/<trace_id>/feedback")
def feedback(pid: int, trace_id: str):
    require_project(pid, "ai.execute")
    b = Body()
    values = {"key": b.str("key", required=True, max_len=50), "comment": b.str("comment", max_len=2000), "run_id": b.str("run_id", max_len=64)}
    score = b.float("score")
    b.check()
    if score is not None and not 0 <= score <= 1:
        raise ApiError(400, "VALIDATION_FAILED", "score 는 0~1 입니다.")
    values["score"] = score
    try:
        return jsonify(traces.add_feedback(pid, trace_id, values, current_user()["id"])), 201
    except traces.TraceError as exc:
        raise _err(exc) from None


@bp.post("/projects/<int:pid>/traces/<trace_id>/to-dataset")
def to_dataset(pid: int, trace_id: str):
    require_project(pid, "ai.manage")
    b = Body()
    dataset_id = b.int("dataset_id", required=True)
    expected = b.str("expected_output", max_len=20000)
    b.check()
    dataset = load_owned("ai_datasets", dataset_id, "ai.manage")
    if dataset["project_id"] != pid:
        raise ApiError(404, "NOT_FOUND", "데이터셋을 찾을 수 없습니다.")
    try:
        return jsonify(traces.to_dataset(pid, trace_id, dataset, expected, current_user()["id"])), 201
    except traces.TraceError as exc:
        raise _err(exc) from None


@bp.post("/projects/<int:pid>/traces/summarize")
def summarize(pid: int):
    require_project(pid, "ai.execute")
    b = Body()
    hours = b.int("hours", default=24, min_value=1, max_value=24 * 90)
    b.check()
    return jsonify(traces.summarize(pid, hours))
