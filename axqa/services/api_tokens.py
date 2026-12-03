"""CI/CD 연동용 프로젝트 API 토큰.

- 토큰은 `axqa_` 로 시작하는 임의 문자열이며 생성 시 한 번만 보여준다. DB 에는 SHA-256 해시만 저장한다.
- 토큰으로 할 수 있는 일은 TOKEN_PERMISSIONS 로 제한된다(결과 업로드·도구 실행·작업/게이트 조회).
  플랫폼 관리, 정책·결함 승인, 증적 다운로드 등은 불가하다.
- 토큰을 만든 사용자의 프로젝트 권한을 넘지 않는다(교집합). 사용자가 프로젝트에서 빠지면 토큰도 무력화된다.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from .. import db
from . import audit

PREFIX = "axqa_"
TOKEN_PERMISSIONS = frozenset({"project.read", "integration.read", "test.execute", "ai.execute", "report.read"})


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create(project_id: int, name: str, user_id: int, days: int | None) -> tuple[int, str]:
    token = PREFIX + secrets.token_urlsafe(32)
    expires = None
    if days:
        expires = (datetime.now(timezone.utc) + timedelta(days=days)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    tid = db.insert("api_tokens", {
        "project_id": project_id, "name": name, "token_prefix": token[:12], "token_hash": _hash(token),
        "created_by": user_id, "created_at": db.utcnow(), "expires_at": expires,
    })
    audit.log("API_TOKEN_CREATE", "api_token", tid, project_id, {"name": name, "expires_at": expires})
    return tid, token


def authenticate(token: str) -> dict | None:
    if not token.startswith(PREFIX):
        return None
    row = db.one("SELECT * FROM api_tokens WHERE token_hash = ?", [_hash(token)])
    if not row or row["revoked_at"] or (row["expires_at"] and row["expires_at"] < db.utcnow()):
        return None
    db.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", [db.utcnow(), row["id"]])
    return row


def revoke(row: dict) -> None:
    db.execute("UPDATE api_tokens SET revoked_at = ? WHERE id = ?", [db.utcnow(), row["id"]])
    audit.log("API_TOKEN_REVOKE", "api_token", row["id"], row["project_id"], {"name": row["name"]})


def public(row: dict) -> dict:
    out = {k: v for k, v in row.items() if k != "token_hash"}
    out["active"] = not row["revoked_at"] and not (row["expires_at"] and row["expires_at"] < db.utcnow())
    return out
