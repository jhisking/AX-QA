"""러너 보안 장치와 실제 Playwright 실행(설치된 경우) 테스트 — 인수 시나리오 4~7."""
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from axqa.services import runner

from .conftest import drain


def _global_playwright() -> Path | None:
    exe = shutil.which("npm")
    if not exe:
        return None
    try:
        root = subprocess.run([exe, "root", "-g"], capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    p = Path(root) / "playwright"
    return p if (p / "cli.js").exists() else None


def test_runner_blocks_unlisted_executable_and_path(settings, tmp_path):
    with pytest.raises(runner.RunnerError, match="허용되지 않은 실행 파일"):
        runner.run(settings, ["bash", "-c", "echo hi"], tmp_path, {}, 10, tmp_path / "x.log")
    with pytest.raises(runner.RunnerError, match="허용되지 않은 작업 폴더"):
        runner.run(settings, [sys.executable, "-V"], Path("/"), {}, 10, tmp_path / "x.log")


def test_runner_timeout_env_isolation_and_masking(settings, tmp_path):
    os.environ["AXQA_TEST_SERVER_SECRET"] = "server-only-secret"
    script = tmp_path / "s.py"
    script.write_text(encoding="utf-8", data="import os,sys,time\nprint('ENVVAL', os.environ.get('AXQA_TEST_SERVER_SECRET'))\n"
                      "print('TOKEN', os.environ.get('MY_TOKEN'))\nprint('mail hong@corp.kr')\nsys.stdout.flush()\ntime.sleep(30)\n")
    log = tmp_path / "run.log"
    out = runner.run(settings, [sys.executable, str(script)], tmp_path, {"MY_TOKEN": "tok-12345"}, 3, log,
                     secrets_to_mask=["tok-12345"])
    text = log.read_text(encoding="utf-8")
    assert out.timed_out is True
    assert "server-only-secret" not in text and "ENVVAL None" in text  # 서버 환경변수 비전달
    assert "tok-12345" not in text and "[SECRET]" in text  # 비밀값 마스킹
    assert "hong@corp.kr" not in text


PAGE = "<html><head><title>AX-QA 데모</title></head><body><h1 id='h'>안녕하세요</h1></body></html>".encode()


class _Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE)


@pytest.mark.skipif(_global_playwright() is None or not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and not Path.home().joinpath(".cache/ms-playwright").exists(),
                    reason="Playwright(전역 설치)와 브라우저가 필요")
def test_real_playwright_run_end_to_end(app, admin, project, tmp_path):
    """연결 등록 → 연결 테스트 → 실제 브라우저 테스트 실행 → JUnit 수집 → 결과·측정값·증적."""
    pw = _global_playwright()
    ws = tmp_path / "e2e"
    (ws / "node_modules" / ".bin").mkdir(parents=True)
    (ws / "node_modules" / "playwright").symlink_to(pw)
    (ws / "node_modules" / ".bin" / "playwright").symlink_to(pw / "cli.js")
    (ws / "tests").mkdir()
    (ws / "playwright.config.js").write_text("module.exports = { testDir: './tests', timeout: 20000, use: { headless: true } };\n")
    (ws / "tests" / "home.spec.js").write_text(
        "const { test, expect } = require('playwright/test');\n"
        "test('제목 확인', async ({ page }) => { await page.goto(process.env.BASE_URL); await expect(page).toHaveTitle('AX-QA 데모'); });\n"
        "test('의도된 실패', async ({ page }) => { await page.goto(process.env.BASE_URL); await expect(page.locator('#h')).toHaveText('다른 문구', { timeout: 1000 }); });\n")
    server = HTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        pid = project["id"]
        env = admin.post(f"/api/v1/projects/{pid}/environments",
                         {"name": "검증", "environment_type": "TEST", "base_url": f"http://127.0.0.1:{server.server_port}"}).json
        integ = admin.post(f"/api/v1/projects/{pid}/integrations", {"tool_type": "PLAYWRIGHT", "environment_id": env["id"],
                                                                    "config": {"workspace": str(ws), "executable": "playwright"}}).json
        t = admin.post(f"/api/v1/integrations/{integ['id']}/test-connection").json
        assert t["status"] == "CONNECTED", t
        job = admin.post(f"/api/v1/integrations/{integ['id']}/run", {"timeout_sec": 300}).json
        drain(app)
        job = admin.get(f"/api/v1/jobs/{job['id']}").json
        assert job["status"] == "SUCCEEDED", (job, admin.get(f"/api/v1/jobs/{job['id']}/log").json)
        run = admin.get(f"/api/v1/test-runs/{job['result']['test_run_id']}").json
        assert run["counts"] == {"PASS": 1, "FAIL": 1} and run["environment_id"] == env["id"]
        assert {e["file_name"] for e in job["evidence"]} >= {"runner.log", "results.xml"}
        d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
        m = next(x for x in d["score"]["metrics"] if x["metric_code"] == "FUNC_PASS_RATE")
        assert m["value"] == 50.0 and m["source"]["measurements"][0]["tool_type"] == "PLAYWRIGHT"
        # 실패 → 결함 → 수정 → 재검증 시 같은 도구로 재실행 작업 등록
        failed = next(r for r in admin.get(f"/api/v1/test-runs/{run['id']}/results").json if r["result_status"] == "FAIL")
        d1 = admin.post(f"/api/v1/projects/{pid}/defects", {"title": "문구 불일치", "severity": "LOW",
                                                            "related_test_result_id": failed["id"]}).json
        admin.patch(f"/api/v1/defects/{d1['id']}", {"status": "IN_PROGRESS"})
        admin.patch(f"/api/v1/defects/{d1['id']}", {"status": "FIXED", "resolution": "문구 수정"})
        rt = admin.post(f"/api/v1/defects/{d1['id']}/retest").json
        assert rt["retest_job"]["job_type"] == "TOOL_RUN"
    finally:
        server.shutdown()
