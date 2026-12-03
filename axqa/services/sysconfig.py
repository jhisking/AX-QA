"""시스템 설정 저장소(system_settings 테이블, JSON 값). 관리자 화면에서 바꾸는 설정을 보관한다.
비밀값(SMTP 비밀번호 등)은 값에 넣지 않고 crypto secret ref 로만 저장한다."""
from __future__ import annotations

import json
from typing import Any

from .. import db


def get(key: str, default: Any = None) -> Any:
    row = db.one("SELECT value_json FROM system_settings WHERE key = ?", [key])
    if not row:
        return default
    value = db.loads(row["value_json"], default)
    if isinstance(default, dict) and isinstance(value, dict):
        return {**default, **value}
    return value


def put(key: str, value: Any, user_id: int | None) -> None:
    now = db.utcnow()
    if db.one("SELECT key FROM system_settings WHERE key = ?", [key]):
        db.execute("UPDATE system_settings SET value_json = ?, updated_by = ?, updated_at = ? WHERE key = ?",
                   [json.dumps(value, ensure_ascii=False), user_id, now, key])
    else:
        db.insert("system_settings", {"key": key, "value_json": value, "updated_by": user_id, "updated_at": now})
