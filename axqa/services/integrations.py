"""도구 연계 설정 관리(명세 4.5)."""
from __future__ import annotations

from pathlib import Path

from .. import db
from ..config import Settings
from ..integrations import registry
from ..integrations.base import CONNECTION_TEST, AdapterError, IntegrationContext
from ..security import crypto
from . import audit, notifications, runner


class IntegrationError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def public(row: dict) -> dict:
    adapter = registry.get(row["tool_type"])
    out = {k: v for k, v in row.items() if k not in ("credential_secret_ref", "config_json")}
    out["config"] = {k: (MASK if _is_secret_key(k) and v else v) for k, v in db.loads(row["config_json"], {}).items()}
    out["has_secret"] = bool(row["credential_secret_ref"])  # 평문은 절대 돌려주지 않는다
    out["enabled"] = bool(row["enabled"])
    out["capabilities"] = sorted(adapter.capabilities) if adapter else []
    out["tool_display_name"] = adapter.display_name if adapter else row["tool_type"]
    out["result_kind"] = adapter.result_kind if adapter else None
    return out


MASK = "********"


def _is_secret_key(key: str) -> bool:
    return "secret" in key and key != "secret_env"


def _clean_config(adapter, config: dict, previous: dict | None = None) -> dict:
    """정의된 설정 항목만 저장한다. 마스킹된 값(********)이 오면 기존 값을 유지한다."""
    allowed = {f.name: f for f in adapter.config_fields if f.type != "secret"}
    clean = {}
    for key, value in (config or {}).items():
        if key in allowed and value not in (None, ""):
            if value == MASK and previous and key in previous:
                value = previous[key]
            clean[key] = value if not isinstance(value, str) else value.strip()[:1000]
    return clean


def initial_status(adapter, endpoint: str | None, config: dict) -> str:
    ctx = IntegrationContext({"endpoint": endpoint}, config, None, None)
    if adapter.capabilities == frozenset({"import"}):
        return "IMPORT_ONLY"
    return "NOT_CONFIGURED" if adapter.missing_config(ctx, CONNECTION_TEST) else "UNKNOWN"


def create(project_id: int, data: dict, user_id: int) -> int:
    adapter = registry.get(data["tool_type"])
    if not adapter:
        raise IntegrationError("UNKNOWN_TOOL", f"지원하지 않는 도구: {data['tool_type']}")
    config = _clean_config(adapter, data.get("config") or {})
    secret_ref = crypto.put_secret(data["secret"]) if data.get("secret") else None
    now = db.utcnow()
    iid = db.insert("tool_integrations", {
        "project_id": project_id, "tool_type": adapter.tool_type,
        "display_name": data.get("display_name") or adapter.display_name, "endpoint": data.get("endpoint"),
        "credential_secret_ref": secret_ref, "config_json": config, "environment_id": data.get("environment_id"),
        "connection_status": initial_status(adapter, data.get("endpoint"), config),
        "license_note": data.get("license_note") or adapter.license_note, "enabled": True,
        "created_by": user_id, "created_at": now, "updated_at": now,
    })
    audit.log("INTEGRATION_CREATE", "tool_integration", iid, project_id,
              {"tool_type": adapter.tool_type, "endpoint": data.get("endpoint"), "secret_set": bool(secret_ref)},
              after=config)
    return iid


def update(row: dict, data: dict) -> None:
    adapter = registry.get(row["tool_type"])
    values: dict = {"updated_at": db.utcnow()}
    for key in ("display_name", "endpoint", "license_note", "environment_id"):
        if key in data:
            values[key] = data[key]
    if "config" in data:
        values["config_json"] = _clean_config(adapter, data["config"], db.loads(row["config_json"], {}))
    if data.get("secret"):
        values["credential_secret_ref"] = crypto.put_secret(data["secret"], row["credential_secret_ref"])
    if data.get("clear_secret"):
        crypto.delete_secret(row["credential_secret_ref"])
        values["credential_secret_ref"] = None
    if "config" in data or "endpoint" in data or data.get("secret"):
        values["connection_status"] = initial_status(
            adapter, values.get("endpoint", row["endpoint"]), values.get("config_json", db.loads(row["config_json"], {})))
    db.update("tool_integrations", row["id"], values)
    audit.log("INTEGRATION_UPDATE", "tool_integration", row["id"], row["project_id"],
              {"fields": sorted(k for k in data if k != "secret"), "secret_changed": bool(data.get("secret"))})


def set_enabled(row: dict, enabled: bool) -> None:
    db.update("tool_integrations", row["id"], {
        "enabled": enabled, "updated_at": db.utcnow(),
        "connection_status": "DISABLED" if not enabled else "UNKNOWN",
    })
    audit.log("INTEGRATION_ENABLE" if enabled else "INTEGRATION_DISABLE", "tool_integration", row["id"], row["project_id"])


def context(row: dict, output_dir: Path | None = None) -> IntegrationContext:
    env = db.one("SELECT * FROM environments WHERE id = ?", [row["environment_id"]]) if row.get("environment_id") else None
    return IntegrationContext(
        integration=row, config=db.loads(row["config_json"], {}),
        secret=crypto.get_secret(row["credential_secret_ref"]), environment=env, output_dir=output_dir,
    )


def test_connection(settings: Settings, row: dict) -> dict:
    """연결 테스트. API 도구는 HTTP 로, CLI 도구는 러너에서 --version 으로 확인한다."""
    adapter = registry.get(row["tool_type"])
    if not row["enabled"]:
        return _save_status(row, "DISABLED", "비활성화된 연계입니다.", None)
    if CONNECTION_TEST not in adapter.capabilities:
        return _save_status(row, "IMPORT_ONLY", "이 도구는 결과 파일 가져오기만 지원합니다.", None)
    ctx = context(row)
    missing = adapter.missing_config(ctx, CONNECTION_TEST)
    if missing:
        return _save_status(row, "NOT_CONFIGURED", f"필수 설정 누락: {', '.join(missing)}", None)
    try:
        if adapter.needs_endpoint or adapter.version_command(ctx) is None:
            result = adapter.test_connection(ctx)
            status, message, version = result.status, result.message, result.version
        else:
            cmd = adapter.version_command(ctx)
            ok, out = runner.run_version(settings, cmd, Path(ctx.config.get("workspace") or "."),
                                         settings.workspace_dir / "logs")
            status, message, version = ("CONNECTED", f"실행 가능: {out}", out) if ok else ("ERROR", out, None)
    except AdapterError as exc:
        status, message, version = "ERROR", str(exc), None
    except Exception as exc:  # 예상 못한 오류도 사용자에게 상태로 보여준다
        status, message, version = "ERROR", f"연결 테스트 오류: {exc.__class__.__name__}", None
    return _save_status(row, status, message, version)


def _save_status(row: dict, status: str, message: str, version: str | None) -> dict:
    values = {"connection_status": status, "last_checked_at": db.utcnow(),
              "last_error": None if status in ("CONNECTED", "IMPORT_ONLY") else message}
    if version:
        values["tool_version"] = version
    db.update("tool_integrations", row["id"], values)
    audit.log("INTEGRATION_TEST", "tool_integration", row["id"], row["project_id"],
              {"status": status, "message": message[:300]}, result="SUCCESS" if status == "CONNECTED" else "FAILED")
    if status == "ERROR":
        notifications.notify_project(row["project_id"], "INTEGRATION_ERROR", f"도구 연결 실패: {row['display_name']}",
                                     message[:500], link="#/integrations",
                                     dedup_key=f"interr:{row['id']}:{db.utcnow()[:13]}")
    return {"status": status, "message": message, "version": version}
