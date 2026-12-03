"""Grafana k6 부하·성능 테스트 연계(명세 2.2.6).

실행: `k6 run --summary-export <output>/summary.json <script>`
결과 형식 두 가지를 모두 지원한다.
- --summary-export(레거시): metrics.<name>.{avg, p(95), ...}, rate 지표는 {value, passes, fails}.
  주의: thresholds 값 true 는 '실패'를 뜻한다(k6 문서 이슈 grafana/k6-docs#30).
- handleSummary(data) JSON: metrics.<name>.values.{...}, thresholds.<expr>.ok
운영계 부하 테스트는 별도 승인·시간대·한도가 필요하다(명세 2.2.6) — 연계 설정의 allow_production 확인.
"""
from __future__ import annotations

import re
from pathlib import Path

from .base import (CONNECTION_TEST, IMPORT, KIND_METRICS, RUN, AdapterError, ConfigField, IngestResult,
                   IntegrationContext, MeasurementResult, RunSpec, ToolAdapter, load_json_file)

SAFE_PATH = re.compile(r"^[\w./\- ]{1,200}$")


class K6Adapter(ToolAdapter):
    tool_type = "K6"
    display_name = "Grafana k6"
    category = "PERFORMANCE"
    result_kind = KIND_METRICS
    capabilities = frozenset({CONNECTION_TEST, RUN, IMPORT})
    import_extensions = (".json",)
    config_fields = [
        ConfigField("workspace", "스크립트 폴더", "path", required=True),
        ConfigField("script", "스크립트 파일", "text", required=True, default="script.js"),
        ConfigField("executable", "실행 파일", "text", default="k6"),
        ConfigField("vus", "가상 사용자 수(--vus)", "number", help="비우면 스크립트 options 사용"),
        ConfigField("duration", "지속 시간(--duration)", "text", help="예: 30s, 5m"),
        ConfigField("allow_production", "운영 환경 실행 승인", "select", default="false", options=["false", "true"],
                    help="운영(PROD) 환경 대상 실행은 승인된 경우에만 true"),
    ]
    description = "요청 처리량·오류율·P90/P95/P99·check·threshold 수집"
    license_note = "AGPL-3.0 (무료 CLI). 별도 Runner 에서 실행 권장"
    docs_url = "https://grafana.com/oss/k6/"

    def version_command(self, ctx: IntegrationContext) -> list[str]:
        return [ctx.config.get("executable") or "k6", "version"]

    def build_run(self, ctx: IntegrationContext) -> RunSpec:
        if ctx.environment and ctx.environment.get("environment_type") == "PROD" \
                and str(ctx.config.get("allow_production")).lower() != "true":
            raise AdapterError("운영(PROD) 환경 부하 테스트는 연계 설정에서 승인(allow_production=true) 후 실행할 수 있습니다.")
        script = ctx.config.get("script") or ""
        if not SAFE_PATH.match(script) or ".." in script:
            raise AdapterError("script 값이 올바르지 않습니다.")
        argv = [ctx.config.get("executable") or "k6", "run", "--summary-export", str(ctx.output_dir / "summary.json")]
        if ctx.config.get("vus"):
            argv += ["--vus", str(int(ctx.config["vus"]))]
        if ctx.config.get("duration"):
            if not re.match(r"^\d+(ms|s|m|h)$", str(ctx.config["duration"])):
                raise AdapterError("duration 형식 예: 30s, 5m")
            argv += ["--duration", str(ctx.config["duration"])]
        argv.append(script)
        env = {"K6_NO_USAGE_REPORT": "true"}
        if ctx.environment and ctx.environment.get("base_url"):
            env["BASE_URL"] = ctx.environment["base_url"]
        return RunSpec(argv=argv, cwd=Path(ctx.config["workspace"]), env=env, result_files=["summary.json"])

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        if not files:
            raise AdapterError("결과 파일이 없습니다.")
        return parse_summary(load_json_file(files[0]))


def parse_summary(data: dict) -> IngestResult:
    metrics = data.get("metrics") if isinstance(data, dict) else None
    if not isinstance(metrics, dict):
        raise AdapterError("k6 summary JSON 형식이 아닙니다(metrics 없음).")
    result = IngestResult(kind=KIND_METRICS)

    def vals(name: str) -> dict:
        m = metrics.get(name) or {}
        return m.get("values", m) if isinstance(m, dict) else {}

    duration = vals("http_req_duration")
    if "p(95)" in duration:
        result.measurements.append(MeasurementResult("PERF_P95_MS", float(duration["p(95)"]),
                                                     formula="k6 http_req_duration p(95)"))
    failed = vals("http_req_failed")
    if failed:
        rate = failed.get("rate", failed.get("value"))
        passes, fails = failed.get("passes"), failed.get("fails")
        if passes is not None and fails is not None and (passes + fails) > 0:
            # http_req_failed 의 passes 는 '실패한 요청 수'(값이 true 인 표본 수)다.
            result.measurements.append(MeasurementResult(
                "PERF_ERROR_RATE", round(passes * 100.0 / (passes + fails), 4), passes, passes + fails,
                formula="실패 요청 수 ÷ 전체 요청 수 × 100 (k6 http_req_failed)"))
        elif rate is not None:
            result.measurements.append(MeasurementResult("PERF_ERROR_RATE", float(rate) * 100,
                                                         formula="k6 http_req_failed rate × 100"))
    checks = vals("checks")
    if checks and checks.get("passes") is not None and checks.get("fails") is not None:
        total = checks["passes"] + checks["fails"]
        if total:
            result.measurements.append(MeasurementResult(
                "PERF_CHECK_PASS_RATE", round(checks["passes"] * 100.0 / total, 4), checks["passes"], total,
                formula="k6 checks passes ÷ (passes + fails) × 100"))

    thresholds = []
    for name, m in metrics.items():
        th = m.get("thresholds") if isinstance(m, dict) else None
        if not isinstance(th, dict):
            continue
        for expr, value in th.items():
            ok = value.get("ok") if isinstance(value, dict) else (not bool(value))  # 레거시: true=실패
            thresholds.append({"metric": name, "threshold": expr, "ok": bool(ok)})
    reqs = vals("http_reqs")
    result.summary = {
        "http_reqs": reqs.get("count"), "rps": reqs.get("rate"),
        "latency_ms": {k: duration.get(k) for k in ("avg", "med", "p(90)", "p(95)", "p(99)", "max") if k in duration},
        "thresholds": thresholds,
        "thresholds_failed": sum(1 for t in thresholds if not t["ok"]),
        "vus_max": (vals("vus_max") or {}).get("max", (vals("vus_max") or {}).get("value")),
    }
    if not result.measurements:
        result.warnings.append("http_req_duration / http_req_failed / checks 지표가 없습니다.")
    return result
