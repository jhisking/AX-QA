#!/usr/bin/env python3
"""AX-QA CI/CD 연동 클라이언트 — Jenkins·GitLab CI 등에서 사용(Python 3.8+, 표준 라이브러리만 사용).

환경변수: AXQA_URL (예: http://axqa.internal:8080), AXQA_TOKEN (프로젝트 > CI/CD 연동에서 발급)

  axqa_ci.py upload --integration 3 --file results.xml [--file b.xml] [--commit SHA] [--suite 1] [--dataset 2] [--wait]
  axqa_ci.py run    --integration 3 [--environment 1] [--commit SHA] [--wait]
  axqa_ci.py collect --integration 4 [--wait]
  axqa_ci.py job    --id 15 [--wait]
  axqa_ci.py gate   --project 1 [--allow PASS,WARN] [--commit SHA]

종료 코드: 0 성공/게이트 통과, 1 게이트 미통과·작업 실패, 2 사용 오류·통신 오류
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

TERMINAL = {"SUCCEEDED", "FAILED", "CANCELLED", "TIMEOUT", "PARTIAL", "NOT_CONFIGURED"}


def _call(method: str, path: str, body: bytes | None = None, content_type: str | None = None) -> dict:
    base = os.environ.get("AXQA_URL", "").rstrip("/")
    token = os.environ.get("AXQA_TOKEN", "")
    if not base or not token:
        sys.exit("AXQA_URL, AXQA_TOKEN 환경변수가 필요합니다.")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(f"{base}/api/v1{path}", data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            err = json.loads(exc.read().decode("utf-8"))
        except ValueError:
            err = {"message": str(exc)}
        print(f"[AX-QA] HTTP {exc.code} {err.get('code', '')}: {err.get('message')}", file=sys.stderr)
        sys.exit(2)
    except urllib.error.URLError as exc:
        print(f"[AX-QA] 연결 실패: {exc.reason}", file=sys.stderr)
        sys.exit(2)


def _json(method: str, path: str, data: dict) -> dict:
    return _call(method, path, json.dumps({k: v for k, v in data.items() if v is not None}).encode(), "application/json")


def _multipart(fields: dict, files: list[Path]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        if v is None:
            continue
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for f in files:
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{f.name}"\r\n'
                     f"Content-Type: {ctype}\r\n\r\n".encode() + f.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def wait_job(job_id: int, timeout: int) -> dict:
    deadline = time.time() + timeout
    while True:
        job = _call("GET", f"/jobs/{job_id}")
        if job["status"] in TERMINAL:
            return job
        if time.time() > deadline:
            print(f"[AX-QA] 작업 #{job_id} 대기 시간 초과(상태 {job['status']})", file=sys.stderr)
            sys.exit(1)
        time.sleep(3)


def report_job(job: dict, wait: bool, timeout: int) -> int:
    print(f"[AX-QA] 작업 #{job['id']} {job['status']}")
    if not wait:
        return 0 if job["status"] not in ("FAILED", "NOT_CONFIGURED") else 1
    job = wait_job(job["id"], timeout)
    result = job.get("result") or {}
    print(f"[AX-QA] 작업 #{job['id']} 완료: {job['status']} {job.get('error_message') or ''}")
    for key in ("test_run_id", "evaluation_id", "findings", "measurements"):
        if key in result:
            print(f"        {key}: {result[key]}")
    return 0 if job["status"] in ("SUCCEEDED", "PARTIAL") else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AX-QA CI/CD 클라이언트")
    sub = ap.add_subparsers(dest="cmd", required=True)
    up = sub.add_parser("upload")
    up.add_argument("--integration", type=int, required=True)
    up.add_argument("--file", action="append", required=True)
    for p in (up, sub.add_parser("run"), sub.add_parser("collect")):
        if p is not up:
            p.add_argument("--integration", type=int, required=True)
        p.add_argument("--environment", type=int)
        p.add_argument("--commit")
        p.add_argument("--suite", type=int)
        p.add_argument("--dataset", type=int)
        p.add_argument("--model")
        p.add_argument("--prompt-version")
        p.add_argument("--wait", action="store_true")
        p.add_argument("--timeout", type=int, default=3600)
    jp = sub.add_parser("job")
    jp.add_argument("--id", type=int, required=True)
    jp.add_argument("--wait", action="store_true")
    jp.add_argument("--timeout", type=int, default=3600)
    gp = sub.add_parser("gate")
    gp.add_argument("--project", type=int, required=True)
    gp.add_argument("--allow", default="PASS")
    gp.add_argument("--commit")
    a = ap.parse_args(argv)

    if a.cmd == "gate":
        q = f"?allow={a.allow}" + (f"&commit_sha={a.commit}" if a.commit else "")
        g = _call("GET", f"/projects/{a.project}/gate{q}")
        print(f"[AX-QA] 품질 게이트: {g['gate_status']} (종합 점수 {g['total_score']}, 정책 v{g['policy_version']}, "
              f"측정 지표 {g['measured']}/{g['metrics']}) → {'통과' if g['passed'] else '미통과'}")
        for r in g["reasons"]:
            print(f"        [{r['level']}] {r['message']}")
        return 0 if g["passed"] else 1
    if a.cmd == "job":
        return report_job(_call("GET", f"/jobs/{a.id}"), a.wait, a.timeout)
    params = {"environment_id": a.environment, "commit_sha": a.commit, "suite_id": a.suite, "dataset_id": a.dataset,
              "model_name": a.model, "prompt_version": a.prompt_version}
    if a.cmd == "upload":
        files = [Path(f) for f in a.file]
        missing = [str(f) for f in files if not f.is_file()]
        if missing:
            print(f"[AX-QA] 파일 없음: {', '.join(missing)}", file=sys.stderr)
            return 2
        body, ctype = _multipart(params, files)
        job = _call("POST", f"/integrations/{a.integration}/import", body, ctype)
    else:
        job = _json("POST", f"/integrations/{a.integration}/{a.cmd}", params)
    return report_job(job, a.wait, a.timeout)


if __name__ == "__main__":
    sys.exit(main())
