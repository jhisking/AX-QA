"""Playwright 웹 E2E 테스트 연계(명세 2.2.5).

실행: 작업 폴더에서 `npx playwright test --reporter=junit` 을 러너로 실행하고
PLAYWRIGHT_JUNIT_OUTPUT_NAME 으로 지정한 결과 파일을 수집한다.
가져오기: JUnit XML 또는 Playwright JSON 리포터 결과.
"""
from __future__ import annotations

import re
from pathlib import Path

from .base import (CONNECTION_TEST, IMPORT, KIND_TEST, RUN, AdapterError, ConfigField, ConnectionResult,
                   IngestResult, IntegrationContext, RunSpec, TestCaseResult, ToolAdapter, load_json_file)
from .junit import parse_junit

SAFE_TOKEN = re.compile(r"^[\w./@:\- ]{1,200}$")


class PlaywrightAdapter(ToolAdapter):
    tool_type = "PLAYWRIGHT"
    display_name = "Playwright"
    category = "FUNCTIONAL"
    result_kind = KIND_TEST
    capabilities = frozenset({CONNECTION_TEST, RUN, IMPORT})
    import_extensions = (".xml", ".json")
    config_fields = [
        ConfigField("workspace", "테스트 프로젝트 폴더", "path", required=True,
                    help="playwright.config 가 있는 폴더. 러너 허용 경로(AXQA_RUNNER_ALLOWED_ROOTS) 안이어야 함"),
        ConfigField("executable", "실행 파일", "text", default="npx", help="npx 또는 node_modules/.bin/playwright"),
        ConfigField("project", "Playwright project(브라우저)", "text", help="예: chromium. 비우면 전체"),
        ConfigField("test_path", "테스트 경로/파일", "text", help="예: tests/login.spec.ts. 비우면 전체"),
        ConfigField("grep", "테스트 이름 필터(--grep)", "text"),
        ConfigField("workers", "동시 실행 수", "number", default=1),
    ]
    description = "브라우저 E2E 테스트 실행 및 JUnit/JSON 결과 수집"
    license_note = "Apache-2.0 (무료)"
    docs_url = "https://playwright.dev/"

    def _base_cmd(self, ctx: IntegrationContext) -> list[str]:
        exe = ctx.config.get("executable") or "npx"
        return [exe, "playwright"] if Path(exe).name.startswith("npx") else [exe]

    def version_command(self, ctx: IntegrationContext) -> list[str]:
        return [*self._base_cmd(ctx), "--version"]

    def build_run(self, ctx: IntegrationContext) -> RunSpec:
        argv = [*self._base_cmd(ctx), "test", "--reporter=junit"]
        for key, flag in (("project", "--project"), ("grep", "--grep")):
            value = ctx.config.get(key)
            if value:
                if not SAFE_TOKEN.match(str(value)):
                    raise AdapterError(f"{key} 값에 허용되지 않는 문자가 있습니다.")
                argv.append(f"{flag}={value}")
        if ctx.config.get("workers"):
            argv.append(f"--workers={int(ctx.config['workers'])}")
        if ctx.config.get("test_path"):
            if not SAFE_TOKEN.match(ctx.config["test_path"]) or ".." in ctx.config["test_path"]:
                raise AdapterError("test_path 값이 올바르지 않습니다.")
            argv.append(ctx.config["test_path"])
        env = {"PLAYWRIGHT_JUNIT_OUTPUT_NAME": str(ctx.output_dir / "results.xml"), "CI": "1"}
        if ctx.environment and ctx.environment.get("base_url"):
            env["BASE_URL"] = ctx.environment["base_url"]
            env["PLAYWRIGHT_BASE_URL"] = ctx.environment["base_url"]
        return RunSpec(argv=argv, cwd=Path(ctx.config["workspace"]), env=env, result_files=["results.xml"])

    def test_connection(self, ctx: IntegrationContext) -> ConnectionResult:  # 러너에서 실행(services/integrations.py)
        raise NotImplementedError

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        result = IngestResult(kind=KIND_TEST)
        for f in files:
            if f.suffix.lower() == ".json":
                tests, version = _parse_json_report(f)
                result.tool_version = version or result.tool_version
            else:
                tests, _ = parse_junit(f)
            result.tests.extend(tests)
        result.summary = {
            "tests": len(result.tests),
            "passed": sum(t.status == "PASS" for t in result.tests),
            "failed": sum(t.status in ("FAIL", "ERROR") for t in result.tests),
            "skipped": sum(t.status == "SKIPPED" for t in result.tests),
        }
        return result


_STATUS = {"expected": "PASS", "flaky": "PASS", "unexpected": "FAIL", "skipped": "SKIPPED"}


def _parse_json_report(path: Path) -> tuple[list[TestCaseResult], str | None]:
    data = load_json_file(path)
    if not isinstance(data, dict) or "suites" not in data:
        raise AdapterError(f"{path.name}: Playwright JSON 리포트 형식이 아닙니다.")
    out: list[TestCaseResult] = []

    def walk(suite: dict, prefix: list[str]) -> None:
        title = suite.get("title") or ""
        path_titles = prefix + ([title] if title else [])
        for spec in suite.get("specs", []):
            for test in spec.get("tests", []):
                results = test.get("results") or [{}]
                last = results[-1]
                error = last.get("error") or {}
                name = " › ".join(path_titles[1:] + [spec.get("title", "")]) or spec.get("title", "")
                out.append(TestCaseResult(
                    name=spec.get("title") or name,
                    external_id=f"{spec.get('file', '')}::{name}",
                    status=_STATUS.get(test.get("status"), "ERROR"),
                    duration_ms=int(last.get("duration") or 0),
                    error=(error.get("message") or "")[:4000] or None,
                    browser=test.get("projectName"),
                ))
        for child in suite.get("suites", []):
            walk(child, path_titles)

    for s in data["suites"]:
        walk(s, [])
    version = (data.get("config") or {}).get("version")
    return out, version
