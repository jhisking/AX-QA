"""감사 로그(명세 0장 규칙 9, 4.9).

각 행은 이전 행의 해시(prev_hash)를 포함한 entry_hash를 가진다. 중간 행이 수정·삭제되면
verify_chain()에서 불일치가 드러난다(위변조 탐지). 운영 환경에서는 주기적으로
export하여 별도 저장소에 보관하는 것을 권장한다.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .. import db

GENESIS = "0" * 64


def _context() -> dict[str, Any]:
    try:
        from flask import g, has_request_context, request
    except ImportError:  # pragma: no cover
        return {}
    if not has_request_context():
        return {}
    user = getattr(g, "user", None) or {}
    return {
        "actor_id": user.get("id"),
        "actor_name": user.get("username"),
        "ip_address": request.headers.get("X-Forwarded-For", request.remote_addr),
        "correlation_id": getattr(g, "correlation_id", None),
    }


def content_hash(value: Any) -> str | None:
    if value is None:
        return None
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _entry_hash(prev_hash: str, row: dict[str, Any]) -> str:
    payload = json.dumps(row, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256((prev_hash + payload).encode("utf-8")).hexdigest()


_HASHED_FIELDS = (
    "actor_id", "actor_name", "project_id", "action", "resource_type", "resource_id", "result",
    "detail_json", "before_hash", "after_hash", "ip_address", "correlation_id", "created_at",
)


def log(
    action: str,
    resource_type: str | None = None,
    resource_id: Any = None,
    project_id: int | None = None,
    detail: dict | None = None,
    result: str = "SUCCESS",
    before: Any = None,
    after: Any = None,
    actor: dict | None = None,
) -> int:
    ctx = _context()
    if actor:
        ctx["actor_id"] = actor.get("id")
        ctx["actor_name"] = actor.get("username")
    row = {
        "actor_id": ctx.get("actor_id"),
        "actor_name": ctx.get("actor_name") or ("system" if not ctx.get("actor_id") else None),
        "project_id": project_id,
        "action": action,
        "resource_type": resource_type,
        "resource_id": None if resource_id is None else str(resource_id),
        "result": result,
        "detail_json": json.dumps(detail or {}, ensure_ascii=False, sort_keys=True, default=str),
        "before_hash": content_hash(before),
        "after_hash": content_hash(after),
        "ip_address": ctx.get("ip_address"),
        "correlation_id": ctx.get("correlation_id"),
        "created_at": db.utcnow(),
    }
    with db.transaction():
        prev = db.scalar("SELECT entry_hash FROM audit_logs ORDER BY id DESC LIMIT 1") or GENESIS
        row["prev_hash"] = prev
        row["entry_hash"] = _entry_hash(prev, {k: row[k] for k in _HASHED_FIELDS})
        return db.insert("audit_logs", row)


def verify_chain() -> dict[str, Any]:
    prev = GENESIS
    count = 0
    for row in db.query("SELECT * FROM audit_logs ORDER BY id"):
        expected = _entry_hash(prev, {k: row[k] for k in _HASHED_FIELDS})
        if row["prev_hash"] != prev or row["entry_hash"] != expected:
            return {"valid": False, "checked": count, "broken_at_id": row["id"]}
        prev = row["entry_hash"]
        count += 1
    return {"valid": True, "checked": count, "broken_at_id": None}
