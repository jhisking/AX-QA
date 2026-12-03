"""외부 알림 채널: 이메일(SMTP)·Webhook(메신저 호환) — 명세 13장.

알림은 notification_outbox 에 쌓이고 워커가 발송한다(실패 시 지수 backoff 재시도, 최대 5회).
- 이메일: 시스템 설정 SMTP. 사용자별 구독(notification_prefs.email)이 켜진 이벤트만 발송.
- Webhook: 프로젝트 설정의 webhook_url·webhook_events. JSON 본문에 `text` 필드를 포함해
  Slack·Mattermost·Teams(Incoming Webhook) 등과 호환. 비밀값이 있으면 X-AXQA-Signature(HMAC-SHA256) 헤더.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from .. import db
from ..integrations.base import AdapterError, http_request
from ..security import crypto
from . import sysconfig

SMTP_KEY = "smtp"
SMTP_DEFAULT = {"enabled": False, "host": "", "port": 25, "security": "none", "username": "", "password_ref": None,
                "from_addr": "axqa@localhost", "public_base_url": ""}
MAX_ATTEMPTS = 5


def smtp_config() -> dict:
    return sysconfig.get(SMTP_KEY, dict(SMTP_DEFAULT))


def smtp_public() -> dict:
    cfg = smtp_config()
    cfg["has_password"] = bool(cfg.pop("password_ref", None))
    return cfg


def save_smtp(data: dict, user_id: int) -> dict:
    cfg = smtp_config()
    for key in ("enabled", "host", "port", "security", "username", "from_addr", "public_base_url"):
        if key in data and data[key] is not None:
            cfg[key] = data[key]
    if cfg["security"] not in ("none", "starttls", "ssl"):
        raise ValueError("security 는 none, starttls, ssl 중 하나")
    if data.get("password"):
        cfg["password_ref"] = crypto.put_secret(data["password"], cfg.get("password_ref"))
    sysconfig.put(SMTP_KEY, cfg, user_id)
    return smtp_public()


def public_url(path: str = "") -> str:
    base = (smtp_config().get("public_base_url") or "").rstrip("/")
    return f"{base}/{path.lstrip('/')}" if base else path


# ---------- 대기열 ----------
def enqueue_email(to: str, subject: str, body: str, project_id: int | None = None, event_type: str | None = None) -> int | None:
    if not to or not smtp_config()["enabled"]:
        return None
    return db.insert("notification_outbox", {
        "channel": "EMAIL", "target": to, "project_id": project_id, "event_type": event_type, "subject": subject[:300],
        "body": body, "created_at": db.utcnow(), "next_attempt_at": db.utcnow(),
    })


def enqueue_webhook(project_id: int, event_type: str, title: str, body: str, link: str | None) -> int | None:
    row = db.one("SELECT settings_json, project_key, name FROM projects WHERE id = ?", [project_id])
    settings = db.loads(row["settings_json"], {}) if row else {}
    url = settings.get("webhook_url")
    events = settings.get("webhook_events") or []
    if not url or (events and event_type not in events):
        return None
    full_link = public_url(link) if link else None
    payload = {
        "text": f"[AX-QA][{row['project_key']}] {title}" + (f"\n{body}" if body else "") + (f"\n{full_link}" if full_link else ""),
        "event_type": event_type, "project": {"id": project_id, "key": row["project_key"], "name": row["name"]},
        "title": title, "body": body, "link": full_link, "timestamp": db.utcnow(),
    }
    return db.insert("notification_outbox", {
        "channel": "WEBHOOK", "target": url, "project_id": project_id, "event_type": event_type, "subject": title[:300],
        "payload_json": payload, "created_at": db.utcnow(), "next_attempt_at": db.utcnow(),
    })


# ---------- 발송 ----------
def send_email(cfg: dict, to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = cfg["from_addr"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    port = int(cfg.get("port") or 25)
    if cfg.get("security") == "ssl":
        server = smtplib.SMTP_SSL(cfg["host"], port, timeout=20, context=ssl.create_default_context())
    else:
        server = smtplib.SMTP(cfg["host"], port, timeout=20)
    try:
        if cfg.get("security") == "starttls":
            server.starttls(context=ssl.create_default_context())
        if cfg.get("username"):
            server.login(cfg["username"], crypto.get_secret(cfg.get("password_ref")) or "")
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            pass


def send_webhook(url: str, payload: dict, project_id: int | None) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if project_id:
        row = db.one("SELECT settings_json FROM projects WHERE id = ?", [project_id])
        ref = (db.loads(row["settings_json"], {}) if row else {}).get("webhook_secret_ref")
        secret = crypto.get_secret(ref) if ref else None
        if secret:
            headers["X-AXQA-Signature"] = "sha256=" + hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()
    status, body = http_request(url, headers, "POST", data, timeout=15)
    if status >= 300:
        raise AdapterError(f"Webhook 응답 HTTP {status}: {body[:200].decode('utf-8', 'ignore')}")


def process_outbox(limit: int = 20) -> int:
    """대기 중인 외부 알림을 발송한다(워커가 주기적으로 호출)."""
    now = db.utcnow()
    rows = db.query("SELECT * FROM notification_outbox WHERE status = 'PENDING' AND (next_attempt_at IS NULL OR next_attempt_at <= ?) "
                    "ORDER BY id LIMIT ?", [now, limit])
    cfg = smtp_config()
    done = 0
    for row in rows:
        claimed = db.execute("UPDATE notification_outbox SET attempts = attempts + 1 WHERE id = ? AND status = 'PENDING' "
                             "AND attempts = ?", [row["id"], row["attempts"]])
        if not claimed:
            continue
        try:
            if row["channel"] == "EMAIL":
                if not cfg["enabled"]:
                    raise AdapterError("SMTP 가 비활성화되어 있습니다.")
                send_email(cfg, row["target"], row["subject"], row["body"] or "")
            else:
                send_webhook(row["target"], db.loads(row["payload_json"], {}), row["project_id"])
            db.update("notification_outbox", row["id"], {"status": "SENT", "sent_at": db.utcnow(), "last_error": None})
            done += 1
        except Exception as exc:  # 발송 실패는 재시도 대상
            attempts = row["attempts"] + 1
            values = {"last_error": f"{exc.__class__.__name__}: {exc}"[:500]}
            if attempts >= MAX_ATTEMPTS:
                values["status"] = "FAILED"
            else:
                values["next_attempt_at"] = (datetime.now(timezone.utc) + timedelta(seconds=30 * 2 ** attempts)).replace(
                    microsecond=0).isoformat().replace("+00:00", "Z")
            db.update("notification_outbox", row["id"], values)
    return done
