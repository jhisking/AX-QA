"""실행 오케스트레이션: Job 생성·상태 전이·워커(명세 4.6).

상태 전이
  QUEUED / SCHEDULED → RUNNING → COLLECTING → SUCCEEDED | PARTIAL | FAILED | TIMEOUT | CANCELLED
  필수 설정이 없으면 생성 시점에 NOT_CONFIGURED(종료 상태)로 기록한다.
  실패 시 max_retries 범위에서 지수 backoff 로 SCHEDULED 재등록한다.

워커는 DB 를 큐로 사용한다(별도 메시지 브로커 불필요 → 폐쇄망 설치 단순화).
여러 워커 프로세스가 동시에 떠도 UPDATE ... WHERE status IN (...) 조건으로 하나만 작업을 가져간다.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import db
from ..config import Settings
from ..integrations import registry
from ..integrations.base import COLLECT, IMPORT, RUN, AdapterError
from . import audit, evidence, ingest, integrations, notifications, runner, scoring

log = logging.getLogger("axqa.jobs")

TERMINAL = {"SUCCEEDED", "FAILED", "CANCELLED", "TIMEOUT", "PARTIAL", "NOT_CONFIGURED"}
JOB_TYPES = {"TOOL_RUN": RUN, "TOOL_COLLECT": COLLECT, "RESULT_IMPORT": IMPORT, "REPORT": None}


class JobError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class JobCancelled(Exception):
    pass


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def submit(project_id: int, job_type: str, user_id: int | None, *, integration: dict | None = None,
           payload: dict | None = None, idempotency_key: str | None = None, max_retries: int = 0,
           timeout_sec: int | None = None, environment_id: int | None = None, correlation_id: str | None = None,
           settings: Settings | None = None) -> dict:
    if job_type not in JOB_TYPES:
        raise JobError("INVALID_JOB_TYPE", f"알 수 없는 작업 유형: {job_type}")
    if idempotency_key:
        existing = db.one("SELECT * FROM jobs WHERE project_id = ? AND idempotency_key = ?", [project_id, idempotency_key])
        if existing:
            existing["duplicate"] = True
            return existing
    status, error = "QUEUED", None
    if integration is not None:
        adapter = registry.get(integration["tool_type"])
        capability = JOB_TYPES[job_type]
        if not integration["enabled"]:
            status, error = "NOT_CONFIGURED", "비활성화된 도구 연계입니다."
        elif capability not in adapter.capabilities:
            raise JobError("UNSUPPORTED", f"{adapter.display_name} 는 이 작업({job_type})을 지원하지 않습니다.")
        else:
            missing = adapter.missing_config(integrations.context(integration), capability)
            if missing:
                status, error = "NOT_CONFIGURED", f"필수 설정 누락: {', '.join(missing)}"
    now = db.utcnow()
    jid = db.insert("jobs", {
        "project_id": project_id, "job_type": job_type,
        "tool_integration_id": integration["id"] if integration else None,
        "environment_id": environment_id or (integration or {}).get("environment_id"),
        "payload_json": payload or {}, "status": status, "idempotency_key": idempotency_key,
        "max_retries": max_retries, "timeout_sec": timeout_sec or (settings.default_job_timeout_sec if settings else 1800),
        "scheduled_at": now, "error_message": error, "completed_at": now if status in TERMINAL else None,
        "correlation_id": correlation_id or str(uuid.uuid4()), "created_by": user_id, "created_at": now,
    })
    audit.log("JOB_SUBMIT", "job", jid, project_id, {"job_type": job_type, "status": status,
                                                      "integration_id": (integration or {}).get("id")})
    return db.one("SELECT * FROM jobs WHERE id = ?", [jid])


def cancel(job: dict) -> dict:
    if job["status"] in TERMINAL:
        raise JobError("INVALID_STATE", "이미 종료된 작업입니다.")
    if job["status"] in ("QUEUED", "SCHEDULED"):
        db.execute("UPDATE jobs SET status = 'CANCELLED', completed_at = ?, error_message = '사용자 취소' "
                   "WHERE id = ? AND status IN ('QUEUED','SCHEDULED')", [db.utcnow(), job["id"]])
    db.execute("UPDATE jobs SET cancel_requested = 1 WHERE id = ?", [job["id"]])
    audit.log("JOB_CANCEL", "job", job["id"], job["project_id"])
    return db.one("SELECT * FROM jobs WHERE id = ?", [job["id"]])


def retry(job: dict, user_id: int) -> dict:
    if job["status"] not in TERMINAL or job["status"] == "SUCCEEDED":
        raise JobError("INVALID_STATE", "실패·취소·시간초과·미설정 작업만 재실행할 수 있습니다.")
    integration = db.one("SELECT * FROM tool_integrations WHERE id = ?", [job["tool_integration_id"]]) \
        if job["tool_integration_id"] else None
    return submit(job["project_id"], job["job_type"], user_id, integration=integration,
                  payload={**db.loads(job["payload_json"], {}), "retry_of": job["id"]},
                  max_retries=job["max_retries"], timeout_sec=job["timeout_sec"], environment_id=job["environment_id"])


# ---------- 워커 ----------
def claim_next() -> dict | None:
    now = db.utcnow()
    candidates = db.query(
        "SELECT j.* FROM jobs j WHERE j.status IN ('QUEUED','SCHEDULED') AND (j.scheduled_at IS NULL OR j.scheduled_at <= ?) "
        "AND NOT EXISTS (SELECT 1 FROM jobs r WHERE r.status IN ('RUNNING','COLLECTING') "
        "  AND r.tool_integration_id IS NOT NULL AND r.tool_integration_id = j.tool_integration_id) "
        "ORDER BY j.priority, j.id LIMIT 5", [now])
    for job in candidates:
        claimed = db.execute(
            "UPDATE jobs SET status = 'RUNNING', started_at = ?, heartbeat_at = ? WHERE id = ? AND status IN ('QUEUED','SCHEDULED')",
            [now, now, job["id"]])
        if claimed:
            return db.one("SELECT * FROM jobs WHERE id = ?", [job["id"]])
    return None


def recover_stale(stale_after_sec: int = 300) -> int:
    """워커가 비정상 종료되어 RUNNING 으로 남은 작업을 FAILED 처리한다."""
    limit = _iso(datetime.now(timezone.utc) - timedelta(seconds=stale_after_sec))
    return db.execute(
        "UPDATE jobs SET status = 'FAILED', completed_at = ?, error_message = '워커 중단으로 실행이 완료되지 않았습니다. 재실행하세요.' "
        "WHERE status IN ('RUNNING','COLLECTING') AND (heartbeat_at IS NULL OR heartbeat_at < ?)", [db.utcnow(), limit])


class JobContext:
    def __init__(self, settings: Settings, job: dict):
        self.settings = settings
        self.job = job
        self.payload = db.loads(job["payload_json"], {})
        self.dir = settings.workspace_dir / "jobs" / str(job["id"])
        self.dir.mkdir(parents=True, exist_ok=True)

    def cancelled(self) -> bool:
        db.execute("UPDATE jobs SET heartbeat_at = ? WHERE id = ?", [db.utcnow(), self.job["id"]])
        return bool(db.scalar("SELECT cancel_requested FROM jobs WHERE id = ?", [self.job["id"]]))

    def set_status(self, status: str) -> None:
        db.execute("UPDATE jobs SET status = ?, heartbeat_at = ? WHERE id = ?", [status, db.utcnow(), self.job["id"]])


def execute(settings: Settings, job: dict) -> None:
    ctx = JobContext(settings, job)
    status, error, result = "SUCCEEDED", None, {}
    try:
        handler = {"TOOL_RUN": _run_tool, "TOOL_COLLECT": _collect_tool, "RESULT_IMPORT": _import_result,
                   "REPORT": _report}[job["job_type"]]
        result = handler(ctx) or {}
        if result.get("warnings"):
            status = "PARTIAL"
        if result.get("_status"):
            status = result.pop("_status")
    except JobCancelled:
        status, error = "CANCELLED", "사용자 취소"
    except TimeoutError as exc:
        status, error = "TIMEOUT", str(exc)
    except (AdapterError, runner.RunnerError, JobError) as exc:
        status, error = "FAILED", str(exc)
    except Exception as exc:  # 예기치 못한 오류 — 스택은 서버 로그에만 남긴다
        log.error("job %s failed\n%s", job["id"], traceback.format_exc())
        status, error = "FAILED", f"내부 오류: {exc.__class__.__name__}: {exc}"[:500]
    finish(job, status, error, result)


def finish(job: dict, status: str, error: str | None, result: dict) -> None:
    retry_count = job["retry_count"]
    if status in ("FAILED", "TIMEOUT") and retry_count < job["max_retries"]:
        delay = 30 * (2 ** retry_count)
        db.update("jobs", job["id"], {
            "status": "SCHEDULED", "retry_count": retry_count + 1, "error_message": error,
            "scheduled_at": _iso(datetime.now(timezone.utc) + timedelta(seconds=delay)),
            "result_json": result,
        })
        audit.log("JOB_RETRY_SCHEDULED", "job", job["id"], job["project_id"], {"delay_sec": delay, "error": error})
        return
    db.update("jobs", job["id"], {"status": status, "error_message": error, "completed_at": db.utcnow(),
                                  "result_json": result})
    audit.log("JOB_FINISH", "job", job["id"], job["project_id"], {"status": status, "error": error},
              result="SUCCESS" if status in ("SUCCEEDED", "PARTIAL") else "FAILED")
    if status in ("FAILED", "TIMEOUT"):
        notifications.notify_project(job["project_id"], "JOB_FAILED", f"작업 실패: #{job['id']} {job['job_type']}",
                                     error or "", link=f"#/jobs/{job['id']}", dedup_key=f"job:{job['id']}")
    if status in ("SUCCEEDED", "PARTIAL") and job["job_type"] != "REPORT":
        scoring.recalculate(job["project_id"], f"job:{job['id']}")


# ---------- 작업 처리기 ----------
def _integration(job: dict) -> dict:
    row = db.one("SELECT * FROM tool_integrations WHERE id = ?", [job["tool_integration_id"]])
    if not row or row["deleted_at"]:
        raise JobError("NOT_FOUND", "도구 연계가 삭제되었습니다.")
    return row


def _store_raw(job: dict, path: Path, name: str | None = None) -> int:
    return evidence.store(job["project_id"], "JOB", job["id"], name or path.name, path, job["created_by"],
                          classification="CONFIDENTIAL", is_raw=True, description="도구 원본 결과")


def _run_tool(ctx: JobContext) -> dict:
    job = ctx.job
    row = _integration(job)
    adapter = registry.get(row["tool_type"])
    out_dir = ctx.dir / "output"
    out_dir.mkdir(exist_ok=True)
    ictx = integrations.context(row, output_dir=out_dir)
    if job["environment_id"]:
        ictx.environment = db.one("SELECT * FROM environments WHERE id = ?", [job["environment_id"]])
    spec = adapter.build_run(ictx)
    log_path = ctx.dir / "runner.log"
    outcome = runner.run(ctx.settings, spec.argv, spec.cwd, spec.env, job["timeout_sec"], log_path,
                         is_cancelled=ctx.cancelled, secrets_to_mask=[ictx.secret] if ictx.secret else [])
    log_id = evidence.store(job["project_id"], "JOB", job["id"], "runner.log", log_path, job["created_by"],
                            classification="CONFIDENTIAL", is_raw=True, description="러너 실행 로그")
    db.update("jobs", job["id"], {"log_evidence_id": log_id})
    if outcome.cancelled:
        raise JobCancelled()
    if outcome.timed_out:
        raise TimeoutError(f"제한 시간({job['timeout_sec']}초) 초과")
    files = []
    for pattern in spec.result_files:
        files.extend(sorted(p for p in out_dir.glob(pattern) if p.is_file()))
    if not files:
        raise JobError("NO_RESULT", f"결과 파일이 생성되지 않았습니다(exit {outcome.exit_code}). 실행 로그를 확인하세요.")
    ctx.set_status("COLLECTING")
    raw_ids = [_store_raw(job, f) for f in files]
    result = adapter.parse(ictx, files)
    payload = {**ctx.payload, "correlation_id": job["correlation_id"], "started_at": job["started_at"]}
    out = ingest.persist(job["project_id"], row, result, job=job, raw_evidence_id=raw_ids[0],
                         user_id=job["created_by"], params=payload)
    out.update({"exit_code": outcome.exit_code, "duration_sec": outcome.duration_sec, "raw_evidence_ids": raw_ids})
    return out


def _collect_tool(ctx: JobContext) -> dict:
    job = ctx.job
    row = _integration(job)
    adapter = registry.get(row["tool_type"])
    ictx = integrations.context(row)
    result, raw = adapter.collect(ictx)
    ctx.set_status("COLLECTING")
    raw_path = ctx.dir / f"{row['tool_type'].lower()}-response.json"
    raw_path.write_bytes(raw)
    raw_id = _store_raw(job, raw_path)
    out = ingest.persist(job["project_id"], row, result, job=job, raw_evidence_id=raw_id,
                         user_id=job["created_by"], params={**ctx.payload, "correlation_id": job["correlation_id"]})
    out["raw_evidence_ids"] = [raw_id]
    return out


def _import_result(ctx: JobContext) -> dict:
    job = ctx.job
    row = _integration(job)
    adapter = registry.get(row["tool_type"])
    ids = ctx.payload.get("evidence_ids") or []
    files = []
    for eid in ids:
        ev = db.one("SELECT * FROM evidence WHERE id = ? AND project_id = ?", [eid, job["project_id"]])
        if not ev:
            raise JobError("NOT_FOUND", f"증적 #{eid} 를 찾을 수 없습니다.")
        target = ctx.dir / f"{eid}-{ev['file_name']}"
        target.write_bytes(evidence.storage().path(ev["storage_key"]).read_bytes())
        files.append(target)
    if not files:
        raise JobError("NO_RESULT", "가져올 결과 파일이 없습니다.")
    ctx.set_status("COLLECTING")
    result = adapter.parse(integrations.context(row), files)
    out = ingest.persist(job["project_id"], row, result, job=job, raw_evidence_id=ids[0], user_id=job["created_by"],
                         params={**ctx.payload, "imported": True, "correlation_id": job["correlation_id"]})
    return out


def _report(ctx: JobContext) -> dict:
    from . import reports
    return reports.generate(ctx.payload["report_id"])


class Worker:
    """DB 큐 폴링 워커. 서버에 내장(스레드)하거나 `python -m axqa worker` 로 별도 실행한다."""

    def __init__(self, settings: Settings, threads: int | None = None):
        self.settings = settings
        self.threads = threads or settings.worker_threads
        self._stop = threading.Event()
        self._pool: list[threading.Thread] = []

    def start(self) -> None:
        recover_stale()
        for i in range(self.threads):
            t = threading.Thread(target=self._loop, name=f"axqa-worker-{i}", daemon=True)
            t.start()
            self._pool.append(t)
        t = threading.Thread(target=self._housekeeping, name="axqa-housekeeping", daemon=True)
        t.start()
        self._pool.append(t)

    def _housekeeping(self) -> None:
        """외부 알림 발송(5초 주기)과 정기 유지보수(1시간 주기)."""
        from . import channels, maintenance
        while not self._stop.is_set():
            try:
                channels.process_outbox()
                maintenance.run()
            except Exception:
                log.error("housekeeping error\n%s", traceback.format_exc())
            finally:
                db.close()
            self._stop.wait(5)

    def stop(self) -> None:
        self._stop.set()
        for t in self._pool:
            t.join(timeout=5)

    def run_once(self) -> bool:
        job = claim_next()
        if not job:
            return False
        execute(self.settings, job)
        return True

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if not self.run_once():
                    self._stop.wait(self.settings.worker_poll_seconds)
            except Exception:  # 워커는 죽지 않는다
                log.error("worker loop error\n%s", traceback.format_exc())
                time.sleep(2)
            finally:
                db.close()


def public(job: dict) -> dict:
    out = dict(job)
    out["payload"] = db.loads(out.pop("payload_json"), {})
    out["result"] = db.loads(out.pop("result_json"), {})
    out["cancel_requested"] = bool(out["cancel_requested"])
    return out


def drain(settings: Settings, max_jobs: int = 100) -> int:
    """테스트·CLI 용: 대기 작업을 현재 스레드에서 모두 처리한다."""
    w = Worker(settings, 1)
    n = 0
    while n < max_jobs and w.run_once():
        n += 1
    return n


__all__ = ["submit", "cancel", "retry", "Worker", "public", "drain", "json"]
