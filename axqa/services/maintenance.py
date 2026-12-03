"""정기 유지보수: 증적 보존기간 만료 파기(명세 4.2·4.9·12.2 보유기간 및 파기), 오래된 알림·발송 이력 정리.

- 보존기간(evidence.retention_until)이 지난 증적은 파일을 삭제하고 메타데이터는 남긴다(deleted_at, purged_at).
  해시·파일명·업로더 기록은 감사 추적을 위해 보존한다.
- 프로젝트 설정 legal_hold=true 이면 파기하지 않는다(감사·분쟁 대응).
- 워커가 1시간마다 실행하며, 관리자 화면에서 즉시 실행할 수 있다.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

from .. import db
from . import audit, evidence

_last_run = 0.0
INTERVAL_SEC = 3600


def _iso_days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def purge_expired_evidence() -> dict:
    today = date.today().isoformat()
    rows = db.query(
        "SELECT e.*, p.settings_json FROM evidence e JOIN projects p ON p.id = e.project_id "
        "WHERE e.purged_at IS NULL AND e.retention_until IS NOT NULL AND e.retention_until < ?", [today])
    purged = held = 0
    for row in rows:
        if db.loads(row["settings_json"], {}).get("legal_hold"):
            held += 1
            continue
        try:
            evidence.storage().delete(row["storage_key"])
        except (OSError, ValueError):
            pass
        now = db.utcnow()
        db.update("evidence", row["id"], {"purged_at": now, "deleted_at": row["deleted_at"] or now})
        audit.log("EVIDENCE_PURGE", "evidence", row["id"], row["project_id"],
                  {"file": row["file_name"], "sha256": row["sha256"], "retention_until": row["retention_until"]})
        purged += 1
    return {"evidence_purged": purged, "legal_hold_skipped": held}


def cleanup_notifications(days: int = 180) -> dict:
    n = db.execute("DELETE FROM notifications WHERE read_at IS NOT NULL AND created_at < ?", [_iso_days_ago(days)])
    o = db.execute("DELETE FROM notification_outbox WHERE status = 'SENT' AND created_at < ?", [_iso_days_ago(30)])
    return {"notifications_deleted": n, "outbox_deleted": o}


def run(force: bool = False) -> dict:
    global _last_run
    if not force and time.time() - _last_run < INTERVAL_SEC:
        return {}
    _last_run = time.time()
    from . import traces
    result = {**purge_expired_evidence(), **cleanup_notifications(), "traces_deleted": traces.purge_expired(), "ran_at": db.utcnow()}
    audit.log("MAINTENANCE_RUN", "system", None, detail=result)
    return result
