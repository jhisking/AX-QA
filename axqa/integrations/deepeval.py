"""DeepEval LLM·RAG 평가 연계(명세 2.2.8).

실행: `deepeval test run <test_file>` 을 DEEPEVAL_RESULTS_FOLDER=<output> 으로 실행하면 DeepEval 이
테스트 실행 결과 JSON 을 해당 폴더에 저장한다. 결과 파일(TestRun 모델)을 파싱한다.
- testCases[].{name, input, actualOutput, expectedOutput, success, metricsData[]}
- metricsData[].{name, threshold, success, score, reason, evaluationModel}
필드명은 camelCase(직렬화 alias)와 snake_case 를 모두 허용한다. DeepEval 버전에 따라 형식이
달라질 수 있으므로 연계 전 docs/integrations/deepeval.md 의 확인 절차를 따른다.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..services.catalog import normalize_ai_metric
from .base import (CONNECTION_TEST, IMPORT, KIND_AI, RUN, AdapterError, AICaseResult, AIMetricResult,
                   ConfigField, IngestResult, IntegrationContext, RunSpec, ToolAdapter, load_json_file)

SAFE_PATH = re.compile(r"^[\w./\- ]{1,200}$")


def _g(d: dict, *names, default=None):
    for n in names:
        if n in d and d[n] is not None:
            return d[n]
    return default


class DeepEvalAdapter(ToolAdapter):
    tool_type = "DEEPEVAL"
    display_name = "DeepEval"
    category = "AI"
    result_kind = KIND_AI
    capabilities = frozenset({CONNECTION_TEST, RUN, IMPORT})
    import_extensions = (".json",)
    config_fields = [
        ConfigField("workspace", "평가 코드 폴더", "path", required=True),
        ConfigField("test_file", "테스트 파일", "text", required=True, default="test_eval.py"),
        ConfigField("executable", "실행 파일", "text", default="deepeval"),
        ConfigField("secret_env", "비밀값 환경변수 이름", "text", help="평가 모델 API 키를 전달할 변수명(선택)"),
    ]
    description = "Faithfulness·Answer Relevancy·Contextual Precision/Recall·Hallucination 등 메트릭 수집"
    license_note = "Apache-2.0 (무료). 클라우드(Confident AI) 연동은 사용하지 않음"
    docs_url = "https://github.com/confident-ai/deepeval"

    def version_command(self, ctx: IntegrationContext) -> list[str]:
        return [ctx.config.get("executable") or "deepeval", "--version"]

    def build_run(self, ctx: IntegrationContext) -> RunSpec:
        test_file = ctx.config.get("test_file") or ""
        if not SAFE_PATH.match(test_file) or ".." in test_file:
            raise AdapterError("test_file 값이 올바르지 않습니다.")
        env = {"DEEPEVAL_RESULTS_FOLDER": str(ctx.output_dir), "DEEPEVAL_TELEMETRY_OPT_OUT": "YES"}
        if ctx.secret and ctx.config.get("secret_env"):
            if not re.match(r"^[A-Z][A-Z0-9_]{1,60}$", ctx.config["secret_env"]):
                raise AdapterError("secret_env 는 대문자 환경변수 이름이어야 합니다.")
            env[ctx.config["secret_env"]] = ctx.secret
        return RunSpec(argv=[ctx.config.get("executable") or "deepeval", "test", "run", test_file],
                       cwd=Path(ctx.config["workspace"]), env=env, result_files=["*.json"])

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        result = IngestResult(kind=KIND_AI)
        judges = set()
        for f in files:
            data = load_json_file(f)
            cases = _g(data, "testCases", "test_cases") if isinstance(data, dict) else None
            if not isinstance(cases, list):
                raise AdapterError(f"{f.name}: DeepEval 결과 형식이 아닙니다(testCases 없음).")
            for i, tc in enumerate(cases):
                metrics = []
                for md in _g(tc, "metricsData", "metrics_data", default=[]) or []:
                    name = _g(md, "name", default="metric")
                    model = _g(md, "evaluationModel", "evaluation_model")
                    if model:
                        judges.add(model)
                    metrics.append(AIMetricResult(
                        name=name, score=_num(_g(md, "score")), threshold=_num(_g(md, "threshold")),
                        passed=_g(md, "success"), reason=(_g(md, "reason", "error", default="") or "")[:2000],
                        method="LLM_JUDGE" if model else "RULE", metric_code=normalize_ai_metric(name),
                    ))
                passed = _g(tc, "success")
                if passed is None and metrics:
                    passed = all(m.passed for m in metrics)
                result.ai_cases.append(AICaseResult(
                    case_key=_g(tc, "name", default=f"test_case_{i}"), passed=passed,
                    input_text=_s(_g(tc, "input")), output_text=_s(_g(tc, "actualOutput", "actual_output")),
                    expected_text=_s(_g(tc, "expectedOutput", "expected_output")), metrics=metrics,
                ))
            result.tool_version = _g(data, "deepevalVersion", "deepeval_version") or result.tool_version
        result.ai_meta = {"evaluator": "deepeval", "judge_model": ", ".join(sorted(judges)) or None}
        result.summary = {"cases": len(result.ai_cases), "passed": sum(1 for c in result.ai_cases if c.passed)}
        return result


def _num(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _s(v):
    if v is None:
        return None
    return v[:8000] if isinstance(v, str) else str(v)[:8000]
