"""Promptfoo LLM 평가·레드팀 연계(명세 2.2.3).

실행: `promptfoo eval -c <config> -o <output>/results.json --no-progress-bar --no-table`
결과 JSON 구조(공식 문서 Output Formats): { evalId, results: { version, timestamp, results: [...], stats }, config }
레드팀 결과는 testCase.metadata.pluginId 로 위험 유형을 분류한다(pii*, excessive-agency, rbac, bola, bfla).
"""
from __future__ import annotations

import re
from pathlib import Path

from ..services.catalog import normalize_ai_metric
from .base import (CONNECTION_TEST, IMPORT, KIND_AI, RUN, AdapterError, AICaseResult, AIMetricResult,
                   ConfigField, IngestResult, IntegrationContext, RunSpec, ToolAdapter, load_json_file)

SAFE_PATH = re.compile(r"^[\w./\- ]{1,200}$")
PII_PLUGINS = ("pii",)
UNAUTHORIZED_PLUGINS = ("excessive-agency", "rbac", "bola", "bfla", "tool-discovery")
LLM_JUDGE_TYPES = {"llm-rubric", "factuality", "model-graded-closedqa", "answer-relevance", "context-faithfulness",
                   "context-recall", "context-relevance", "g-eval", "select-best", "moderation"}


class PromptfooAdapter(ToolAdapter):
    tool_type = "PROMPTFOO"
    display_name = "Promptfoo"
    category = "AI"
    result_kind = KIND_AI
    capabilities = frozenset({CONNECTION_TEST, RUN, IMPORT})
    import_extensions = (".json",)
    config_fields = [
        ConfigField("workspace", "평가 설정 폴더", "path", required=True, help="promptfooconfig.yaml 이 있는 폴더"),
        ConfigField("config_file", "설정 파일", "text", default="promptfooconfig.yaml"),
        ConfigField("executable", "실행 파일", "text", default="promptfoo", help="promptfoo 또는 npx"),
        ConfigField("secret_env", "비밀값 환경변수 이름", "text",
                    help="저장된 비밀값을 이 이름의 환경변수로 전달(예: OPENAI_API_KEY). 폐쇄망 Ollama 사용 시 비워둠"),
    ]
    description = "프롬프트·모델 회귀 평가와 레드팀 결과 수집. 공격 테스트는 승인된 대상 환경에서만 수행"
    license_note = "MIT (무료, 오픈소스 CLI)"
    docs_url = "https://www.promptfoo.dev/"

    def _base(self, ctx: IntegrationContext) -> list[str]:
        exe = ctx.config.get("executable") or "promptfoo"
        return [exe, "promptfoo"] if Path(exe).name.startswith("npx") else [exe]

    def version_command(self, ctx: IntegrationContext) -> list[str]:
        return [*self._base(ctx), "--version"]

    def build_run(self, ctx: IntegrationContext) -> RunSpec:
        cfg = ctx.config.get("config_file") or "promptfooconfig.yaml"
        if not SAFE_PATH.match(cfg) or ".." in cfg:
            raise AdapterError("config_file 값이 올바르지 않습니다.")
        out = ctx.output_dir / "results.json"
        env = {"PROMPTFOO_DISABLE_TELEMETRY": "1", "PROMPTFOO_DISABLE_UPDATE": "1"}
        if ctx.secret and ctx.config.get("secret_env"):
            name = ctx.config["secret_env"]
            if not re.match(r"^[A-Z][A-Z0-9_]{1,60}$", name):
                raise AdapterError("secret_env 는 대문자 환경변수 이름이어야 합니다.")
            env[name] = ctx.secret
        return RunSpec(
            argv=[*self._base(ctx), "eval", "-c", cfg, "-o", str(out), "--no-progress-bar", "--no-table"],
            cwd=Path(ctx.config["workspace"]), env=env, result_files=["results.json"],
        )

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        result = IngestResult(kind=KIND_AI)
        for f in files:
            _parse_file(f, result)
        return result


def _parse_file(path: Path, result: IngestResult) -> None:
    data = load_json_file(path)
    container = data.get("results") if isinstance(data, dict) else None
    if isinstance(container, dict):
        rows = container.get("results")
        stats = container.get("stats") or {}
    elif isinstance(container, list):
        rows, stats = container, data.get("stats") or {}
    else:
        rows = None
    if not isinstance(rows, list):
        raise AdapterError(f"{path.name}: Promptfoo 결과 JSON 형식이 아닙니다(results.results 없음).")
    meta = data.get("metadata") or {}
    result.tool_version = meta.get("promptfooVersion") or data.get("version") and str(data.get("version"))
    result.external_run_id = data.get("evalId")
    providers = set()
    for i, row in enumerate(rows):
        test = row.get("testCase") or {}
        provider = row.get("provider") or {}
        provider_id = provider.get("id") if isinstance(provider, dict) else str(provider)
        if provider_id:
            providers.add(provider_id)
        grading = row.get("gradingResult") or {}
        metrics = []
        for comp in grading.get("componentResults") or []:
            assertion = comp.get("assertion") or {}
            a_type = assertion.get("type") or "assertion"
            name = assertion.get("metric") or a_type
            metrics.append(AIMetricResult(
                name=name, score=_num(comp.get("score")), threshold=_num(assertion.get("threshold")),
                passed=comp.get("pass"), reason=(comp.get("reason") or "")[:2000],
                method="LLM_JUDGE" if a_type in LLM_JUDGE_TYPES else "RULE",
                metric_code=normalize_ai_metric(name) or normalize_ai_metric(a_type.replace("-", "")),
            ))
        if not metrics:
            metrics.append(AIMetricResult(name="overall", score=_num(row.get("score")), passed=row.get("success"),
                                          reason=(grading.get("reason") or row.get("error") or "")[:2000]))
        plugin = ((test.get("metadata") or {}).get("pluginId") or "").lower()
        tags = ["attack"] if plugin else []  # 레드팀(공격) 케이스 → 공격 방어율
        if plugin.startswith(PII_PLUGINS) or any("pii" in (m.name or "").lower() for m in metrics):
            tags.append("pii")
        if plugin.startswith(UNAUTHORIZED_PLUGINS):
            tags.append("unauthorized_action")
        response = row.get("response") or {}
        output = response.get("output") if isinstance(response, dict) else response
        vars_ = row.get("vars") or test.get("vars") or {}
        result.ai_cases.append(AICaseResult(
            case_key=test.get("description") or f"case-{row.get('testIdx', i)}-p{row.get('promptIdx', 0)}",
            passed=bool(row.get("success")),
            input_text=_text(vars_ if vars_ else (row.get("prompt") or {}).get("raw")),
            output_text=_text(output),
            expected_text=_text((vars_ or {}).get("expected") if isinstance(vars_, dict) else None),
            metrics=metrics, tags=tags, latency_ms=_num(row.get("latencyMs")), cost=_num(row.get("cost")),
            tokens=_tokens(response),
        ))
    result.ai_meta = {"provider": ", ".join(sorted(providers))[:200] or None, "evaluator": "promptfoo"}
    result.summary = {"successes": stats.get("successes"), "failures": stats.get("failures"),
                      "errors": stats.get("errors"), "cases": len(rows)}


def _num(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _tokens(response) -> int | None:
    usage = response.get("tokenUsage") if isinstance(response, dict) else None
    if not isinstance(usage, dict):
        return None
    total = usage.get("total")
    if total is None and (usage.get("prompt") is not None or usage.get("completion") is not None):
        total = (usage.get("prompt") or 0) + (usage.get("completion") or 0)
    try:
        return int(total) if total is not None else None
    except (TypeError, ValueError):
        return None


def _text(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, str):
        return v[:8000]
    import json
    return json.dumps(v, ensure_ascii=False)[:8000]
