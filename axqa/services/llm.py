"""LLM Gateway(명세 11.4). 모델 공급자 종속을 줄이고 데이터 반출을 통제한다.

지원 공급자
- ollama: 폐쇄망 로컬 LLM (POST {base_url}/api/chat)
- openai_compatible: vLLM, LM Studio, 사내 LLM Gateway 등 OpenAI 호환 API (POST {base_url}/v1/chat/completions)

데이터 반출 통제(명세 0장 규칙 8)
- 게이트웨이 설정의 internal=true(내부망 모델)가 아니면 외부 전송으로 간주한다.
- 외부 전송은 (1) 서버 설정 AXQA_ALLOW_EXTERNAL_LLM=true, (2) 프로젝트 설정 llm_external_allowed=true
  두 조건을 모두 만족해야 하며, 모든 입력은 전송 전에 마스킹된다.
"""
from __future__ import annotations

import json
import time

from .. import db
from ..config import Settings
from ..integrations.base import AdapterError, http_request
from ..security import crypto
from ..security.masking import mask

SETTINGS_KEY = "llm_gateway"
DEFAULTS = {"enabled": False, "provider": "ollama", "base_url": "http://localhost:11434", "model": "",
            "internal": True, "timeout_sec": 120, "temperature": 0.2, "api_key_ref": None}


class LLMError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def get_config() -> dict:
    row = db.one("SELECT value_json FROM system_settings WHERE key = ?", [SETTINGS_KEY])
    cfg = {**DEFAULTS, **(db.loads(row["value_json"], {}) if row else {})}
    return cfg


def public_config() -> dict:
    cfg = get_config()
    cfg["has_api_key"] = bool(cfg.pop("api_key_ref", None))
    return cfg


def save_config(data: dict, user_id: int) -> dict:
    cfg = get_config()
    for key in ("enabled", "provider", "base_url", "model", "internal", "timeout_sec", "temperature"):
        if key in data:
            cfg[key] = data[key]
    if cfg["provider"] not in ("ollama", "openai_compatible"):
        raise LLMError("INVALID_PROVIDER", "provider 는 ollama 또는 openai_compatible")
    if data.get("api_key"):
        cfg["api_key_ref"] = crypto.put_secret(data["api_key"], cfg.get("api_key_ref"))
    if data.get("clear_api_key"):
        crypto.delete_secret(cfg.get("api_key_ref"))
        cfg["api_key_ref"] = None
    now = db.utcnow()
    if db.one("SELECT key FROM system_settings WHERE key = ?", [SETTINGS_KEY]):
        db.execute("UPDATE system_settings SET value_json = ?, updated_by = ?, updated_at = ? WHERE key = ?",
                   [json.dumps(cfg), user_id, now, SETTINGS_KEY])
    else:
        db.insert("system_settings", {"key": SETTINGS_KEY, "value_json": cfg, "updated_by": user_id, "updated_at": now})
    return public_config()


def check_allowed(settings: Settings, project: dict) -> dict:
    cfg = get_config()
    if not cfg["enabled"] or not cfg["model"]:
        raise LLMError("COPILOT_DISABLED", "LLM Gateway 가 설정되지 않았습니다(시스템 관리 > AI 설정).")
    if not (project.get("settings") or {}).get("copilot_enabled"):
        raise LLMError("COPILOT_DISABLED", "이 프로젝트에서 AI Copilot 사용이 허용되지 않았습니다(프로젝트 설정).")
    if not cfg["internal"]:
        if not settings.allow_external_llm:
            raise LLMError("EXTERNAL_LLM_BLOCKED", "외부 LLM 전송이 서버 정책으로 차단되어 있습니다(AXQA_ALLOW_EXTERNAL_LLM).")
        if not (project.get("settings") or {}).get("llm_external_allowed"):
            raise LLMError("EXTERNAL_LLM_BLOCKED", "이 프로젝트는 외부 LLM 전송이 승인되지 않았습니다.")
    return cfg


def chat(cfg: dict, system: str, user: str) -> dict:
    """마스킹 후 호출한다. 반환: {text, model, masked_items, latency_ms}"""
    ms, mu = mask(system), mask(user)
    masked = ms.total + mu.total
    messages = [{"role": "system", "content": ms.text}, {"role": "user", "content": mu.text}]
    headers = {"Content-Type": "application/json"}
    key = crypto.get_secret(cfg.get("api_key_ref"))
    if key:
        headers["Authorization"] = f"Bearer {key}"
    base = cfg["base_url"].rstrip("/")
    if cfg["provider"] == "ollama":
        url = f"{base}/api/chat"
        body = {"model": cfg["model"], "messages": messages, "stream": False,
                "options": {"temperature": cfg.get("temperature", 0.2)}}
    else:
        url = f"{base}/v1/chat/completions"
        body = {"model": cfg["model"], "messages": messages, "temperature": cfg.get("temperature", 0.2)}
    started = time.monotonic()
    try:
        status, raw = http_request(url, headers, "POST", json.dumps(body).encode(), timeout=int(cfg.get("timeout_sec", 120)))
    except AdapterError as exc:
        raise LLMError("LLM_UNAVAILABLE", str(exc)) from None
    if status >= 400:
        raise LLMError("LLM_ERROR", f"LLM 응답 오류 HTTP {status}: {raw[:200].decode('utf-8', 'ignore')}")
    try:
        data = json.loads(raw)
        if cfg["provider"] == "ollama":
            text = data["message"]["content"]
        else:
            text = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise LLMError("LLM_ERROR", "LLM 응답 형식을 해석할 수 없습니다.") from None
    return {"text": text, "model": data.get("model") or cfg["model"], "masked_items": masked,
            "latency_ms": int((time.monotonic() - started) * 1000)}


def extract_json(text: str):
    """모델 출력에서 첫 JSON 객체/배열을 추출한다."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("\n") + 1:] if "\n" in text else text
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    return None
