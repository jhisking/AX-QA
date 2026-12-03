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
            "internal": True, "timeout_sec": 120, "temperature": 0.2, "api_key_ref": None,
            # 비용 추적(1,000 토큰당 단가, 공급자 가격 변동 시 갱신) · 요청 제한 · 대체 모델
            "cost_per_1k_input": 0.0, "cost_per_1k_output": 0.0, "max_requests_per_minute": 30,
            "fallback_model": "", "fallback_base_url": ""}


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
    for key in ("enabled", "provider", "base_url", "model", "internal", "timeout_sec", "temperature",
                "cost_per_1k_input", "cost_per_1k_output", "max_requests_per_minute", "fallback_model", "fallback_base_url"):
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


def _call(cfg: dict, model: str, base_url: str, messages: list) -> dict:
    headers = {"Content-Type": "application/json"}
    key = crypto.get_secret(cfg.get("api_key_ref"))
    if key:
        headers["Authorization"] = f"Bearer {key}"
    base = base_url.rstrip("/")
    if cfg["provider"] == "ollama":
        url = f"{base}/api/chat"
        body = {"model": model, "messages": messages, "stream": False, "options": {"temperature": cfg.get("temperature", 0.2)}}
    else:
        url = f"{base}/v1/chat/completions"
        body = {"model": model, "messages": messages, "temperature": cfg.get("temperature", 0.2)}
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
            tin, tout = data.get("prompt_eval_count"), data.get("eval_count")
        else:
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            tin, tout = usage.get("prompt_tokens"), usage.get("completion_tokens")
    except (ValueError, KeyError, IndexError, TypeError):
        raise LLMError("LLM_ERROR", "LLM 응답 형식을 해석할 수 없습니다.") from None
    return {"text": text, "model": data.get("model") or model, "tokens_in": tin, "tokens_out": tout}


def chat(cfg: dict, system: str, user: str, purpose: str | None = None, project_id: int | None = None) -> dict:
    """마스킹 후 호출한다. 기본 모델 실패 시 대체 모델(fallback)로 한 번 더 시도한다.
    반환: {text, model, masked_items, latency_ms, tokens_in, tokens_out, cost, fallback}"""
    from ..security import ratelimit
    wait = ratelimit.hit("llm:gateway", int(cfg.get("max_requests_per_minute") or 0))
    if wait:
        raise LLMError("LLM_RATE_LIMITED", f"LLM 요청 한도를 넘었습니다. {wait}초 후 다시 시도하세요.")
    ms, mu = mask(system), mask(user)
    messages = [{"role": "system", "content": ms.text}, {"role": "user", "content": mu.text}]
    attempts = [(cfg["model"], cfg["base_url"], False)]
    if cfg.get("fallback_model"):
        attempts.append((cfg["fallback_model"], cfg.get("fallback_base_url") or cfg["base_url"], True))
    last_error = None
    for model, base_url, is_fallback in attempts:
        started = time.monotonic()
        try:
            res = _call(cfg, model, base_url, messages)
        except LLMError as exc:
            last_error = exc
            _usage(project_id, purpose, cfg, model, None, None, int((time.monotonic() - started) * 1000), False, is_fallback)
            continue
        latency = int((time.monotonic() - started) * 1000)
        cost = None
        if res["tokens_in"] is not None or res["tokens_out"] is not None:
            cost = round((res["tokens_in"] or 0) / 1000 * float(cfg.get("cost_per_1k_input") or 0)
                         + (res["tokens_out"] or 0) / 1000 * float(cfg.get("cost_per_1k_output") or 0), 6)
        _usage(project_id, purpose, cfg, res["model"], res["tokens_in"], res["tokens_out"], latency, True, is_fallback, cost)
        return {**res, "masked_items": ms.total + mu.total, "latency_ms": latency, "cost": cost, "fallback": is_fallback}
    raise last_error


def _usage(project_id, purpose, cfg, model, tin, tout, latency, ok, fallback, cost=None) -> None:
    try:
        db.insert("llm_usage", {"project_id": project_id, "purpose": purpose, "provider": cfg["provider"], "model": model,
                                "tokens_in": tin, "tokens_out": tout, "cost": cost, "latency_ms": latency, "ok": ok,
                                "fallback": fallback, "created_at": db.utcnow()})
    except Exception:  # 사용량 기록 실패가 기능을 막지 않도록
        pass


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
