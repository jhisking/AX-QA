"""Great Expectations 데이터 품질 검증 연계(명세 2.2.10).

실행: 작업 폴더의 검증 스크립트를 `python <script>` 로 실행한다. 스크립트는 Checkpoint/Validator 를
실행하고 결과 JSON 을 환경변수 AXQA_RESULT_FILE 경로에 저장해야 한다(runners/examples 참고).
파싱: ExpectationSuiteValidationResult({success, statistics, results[], meta}) 또는
CheckpointResult({run_results: {...: {validation_result: ...}}}) / 그 목록.
원본 데이터는 저장하지 않고 결과·메타데이터만 수집한다.
"""
from __future__ import annotations

import re
from pathlib import Path

from .base import (CONNECTION_TEST, IMPORT, KIND_METRICS, RUN, AdapterError, ConfigField, IngestResult,
                   IntegrationContext, MeasurementResult, RunSpec, ToolAdapter, load_json_file)

SAFE_PATH = re.compile(r"^[\w./\- ]{1,200}$")


class GreatExpectationsAdapter(ToolAdapter):
    tool_type = "GREAT_EXPECTATIONS"
    display_name = "Great Expectations"
    category = "DATA"
    result_kind = KIND_METRICS
    capabilities = frozenset({CONNECTION_TEST, RUN, IMPORT})
    import_extensions = (".json",)
    config_fields = [
        ConfigField("workspace", "검증 스크립트 폴더", "path", required=True),
        ConfigField("script", "검증 스크립트", "text", required=True, default="run_checkpoint.py"),
        ConfigField("executable", "Python 실행 파일", "text", default="python"),
    ]
    description = "Expectation 성공/실패 건수와 데이터 자산별 검증 결과 수집"
    license_note = "Apache-2.0 (무료, GX Core)"
    docs_url = "https://greatexpectations.io/"

    def version_command(self, ctx: IntegrationContext) -> list[str]:
        return [ctx.config.get("executable") or "python", "-c",
                "import great_expectations as gx; print(gx.__version__)"]

    def build_run(self, ctx: IntegrationContext) -> RunSpec:
        script = ctx.config.get("script") or ""
        if not SAFE_PATH.match(script) or ".." in script:
            raise AdapterError("script 값이 올바르지 않습니다.")
        return RunSpec(argv=[ctx.config.get("executable") or "python", script], cwd=Path(ctx.config["workspace"]),
                       env={"AXQA_RESULT_FILE": str(ctx.output_dir / "validation.json")},
                       result_files=["validation.json"])

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        validations = []
        for f in files:
            validations.extend(_collect_validations(load_json_file(f)))
        if not validations:
            raise AdapterError("Validation 결과를 찾을 수 없습니다.")
        result = IngestResult(kind=KIND_METRICS)
        evaluated = successful = 0
        suites = []
        for v in validations:
            stats = v.get("statistics") or {}
            ev = stats.get("evaluated_expectations")
            ok = stats.get("successful_expectations")
            if ev is None:
                rs = v.get("results") or []
                ev, ok = len(rs), sum(1 for r in rs if r.get("success"))
            evaluated += ev or 0
            successful += ok or 0
            meta = v.get("meta") or {}
            failed = []
            for r in v.get("results") or []:
                if not r.get("success"):
                    cfg = r.get("expectation_config") or {}
                    res = r.get("result") or {}
                    failed.append({
                        "expectation": cfg.get("expectation_type") or cfg.get("type"),
                        "column": (cfg.get("kwargs") or {}).get("column"),
                        "unexpected_count": res.get("unexpected_count"),
                        "element_count": res.get("element_count"),
                    })
            suites.append({
                "suite": meta.get("expectation_suite_name") or v.get("suite_name"),
                "asset": _asset(meta), "success": v.get("success"), "evaluated": ev, "successful": ok,
                "failed_expectations": failed[:100],
            })
            result.tool_version = (meta.get("great_expectations_version") or result.tool_version)
        result.measurements.append(MeasurementResult(
            "DATA_VALIDATION_PASS_RATE", round(successful * 100.0 / evaluated, 4) if evaluated else 0.0,
            successful, evaluated, formula="성공 Expectation ÷ 평가 Expectation × 100"))
        result.summary = {"validations": len(validations), "evaluated": evaluated, "successful": successful,
                          "suites": suites}
        return result


def _asset(meta: dict) -> str | None:
    batch = meta.get("active_batch_definition") or meta.get("batch_spec") or {}
    if isinstance(batch, dict):
        return batch.get("data_asset_name") or batch.get("table_name") or batch.get("path")
    return None


def _collect_validations(data) -> list[dict]:
    if isinstance(data, list):
        out = []
        for item in data:
            out.extend(_collect_validations(item))
        return out
    if not isinstance(data, dict):
        return []
    if "statistics" in data or ("results" in data and "success" in data and isinstance(data.get("results"), list)):
        return [data]
    rr = data.get("run_results")
    if isinstance(rr, dict):
        out = []
        for value in rr.values():
            if isinstance(value, dict):
                out.extend(_collect_validations(value.get("validation_result", value)))
        return out
    if isinstance(rr, list):
        return _collect_validations(rr)
    return []
