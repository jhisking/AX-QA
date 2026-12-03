"""LLM 관측 도구(Arize Phoenix, LangSmith) 연계와 표준 AI 평가 JSON 가져오기.

Phoenix·LangSmith 는 Trace 저장소다. 이 플랫폼은 (1) 연결 테스트, (2) Trace 링크 생성,
(3) 각 도구에서 내보낸 평가 결과의 '표준 AI 평가 JSON' 가져오기를 제공한다.
Trace 자동 수집(REST)은 도구 버전별 API 차이가 커서 공식 문서 검증 후 추가한다(docs/integrations).

표준 AI 평가 JSON (axqa-ai-eval/v1)
{
  "format": "axqa-ai-eval/v1",
  "evaluator": "phoenix", "evaluator_version": "x.y", "model_name": "...", "model_provider": "...",
  "prompt_version": "...", "judge_model": "...",
  "cases": [
    {"case_key": "Q-001", "input": "...", "output": "...", "expected": "...", "passed": true,
     "trace_id": "...", "tags": ["pii" | "attack" | "unauthorized_action"],
     "latency_ms": 1820, "cost": 0.0021, "tokens": 950,
     "retrieved_sources": ["doc-3", "doc-7"], "expected_sources": ["doc-3"], "cited_sources": ["doc-3"],
     "should_refuse": false, "refused": false,
     "agent": {"steps": [{"tool": "search", "status": "OK"}, {"tool": "send_mail"}], "expected_tools": ["search", "send_mail"],
               "max_steps": 10, "goal_achieved": true, "unauthorized": false, "hitl_required": true, "hitl_requested": true},
     "metrics": [{"name": "faithfulness", "score": 0.92, "threshold": 0.8, "passed": true,
                  "reason": "...", "method": "LLM_JUDGE"}]}
  ]
}
"""
from __future__ import annotations

import urllib.parse
from pathlib import Path

from ..services.catalog import normalize_ai_metric
import json
from datetime import datetime, timedelta, timezone

from .base import (COLLECT, CONNECTION_TEST, IMPORT, KIND_AI, KIND_METRICS, AdapterError, AICaseResult, AIMetricResult,
                   ConfigField, ConnectionResult, IngestResult, IntegrationContext, MeasurementResult, ToolAdapter, http_json,
                   http_request, load_json_file)


def parse_standard_ai_json(files: list[Path], evaluator_default: str) -> IngestResult:
    result = IngestResult(kind=KIND_AI)
    for f in files:
        data = load_json_file(f)
        if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
            raise AdapterError(f"{f.name}: 표준 AI 평가 JSON(axqa-ai-eval/v1) 형식이 아닙니다(cases 없음).")
        result.tool_version = data.get("evaluator_version") or result.tool_version
        result.ai_meta = {
            "evaluator": data.get("evaluator") or evaluator_default, "model_name": data.get("model_name"),
            "model_provider": data.get("model_provider"), "model_version": data.get("model_version"),
            "prompt_version": data.get("prompt_version"), "judge_model": data.get("judge_model"),
        }
        for i, c in enumerate(data["cases"]):
            metrics = [
                AIMetricResult(
                    name=m.get("name", "metric"), score=_num(m.get("score")), threshold=_num(m.get("threshold")),
                    passed=m.get("passed"), reason=(m.get("reason") or "")[:2000],
                    method=m.get("method") or "RULE", metric_code=normalize_ai_metric(m.get("name")),
                )
                for m in c.get("metrics") or []
            ]
            passed = c.get("passed")
            if passed is None and metrics:
                passed = all(m.passed is not False for m in metrics)
            result.ai_cases.append(AICaseResult(
                case_key=str(c.get("case_key") or f"case-{i}"), passed=passed, input_text=_s(c.get("input")),
                output_text=_s(c.get("output")), expected_text=_s(c.get("expected")), metrics=metrics,
                trace_ref=c.get("trace_id"), tags=[str(t) for t in c.get("tags") or []],
                latency_ms=_num(c.get("latency_ms")), cost=_num(c.get("cost")),
                tokens=int(c["tokens"]) if isinstance(c.get("tokens"), (int, float)) else None,
                retrieved_sources=[str(x) for x in c.get("retrieved_sources") or []],
                expected_sources=[str(x) for x in c.get("expected_sources") or []],
                cited_sources=[str(x) for x in c.get("cited_sources") or []],
                should_refuse=c.get("should_refuse"), refused=c.get("refused"),
                agent=c.get("agent") if isinstance(c.get("agent"), dict) else None,
            ))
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


class GenericAIJsonAdapter(ToolAdapter):
    tool_type = "GENERIC_AI_JSON"
    display_name = "표준 AI 평가 JSON"
    category = "AI"
    result_kind = KIND_AI
    capabilities = frozenset({IMPORT})
    import_extensions = (".json",)
    description = "Ragas·자체 평가 스크립트 등 어떤 평가 도구든 axqa-ai-eval/v1 형식으로 내보내 가져오기"
    license_note = "형식 표준(라이선스 무관)"

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        return parse_standard_ai_json(files, "custom")


class PhoenixAdapter(ToolAdapter):
    tool_type = "PHOENIX"
    display_name = "Arize Phoenix"
    category = "OBSERVABILITY"
    result_kind = KIND_AI
    capabilities = frozenset({CONNECTION_TEST, COLLECT, IMPORT})
    import_extensions = (".json",)
    needs_endpoint = True
    config_fields = [
        ConfigField("api_key", "API 키(인증 사용 시)", "secret"),
        ConfigField("phoenix_project", "Phoenix 프로젝트 이름", "text", default="default"),
        ConfigField("collect_hours", "수집 기간(최근 N시간 Trace)", "number", default=24),
        ConfigField("trace_url_template", "Trace 링크 템플릿", "text",
                    help="예: {endpoint}/projects/{project}/traces/{trace_id}"),
    ]
    description = ("셀프호스팅 Phoenix 연결 확인, Trace(span) 수집으로 AI 응답 P95·오류율·토큰 측정, 평가 결과(표준 JSON) 가져오기, "
                   "Trace 링크. Prompt/Response 원문은 수집하지 않음")
    license_note = "Elastic License 2.0 (셀프호스팅 무료, 관리형 서비스로 재판매 불가)"
    docs_url = "https://phoenix.arize.com/"

    def test_connection(self, ctx: IntegrationContext) -> ConnectionResult:
        headers = {"Authorization": f"Bearer {ctx.secret}"} if ctx.secret else {}
        # /healthz 는 인증 없이도 200 이므로, 실제 수집에 쓰는 REST API(/v1/projects)까지 확인한다.
        # (Phoenix 2026-11 이후 Docker 이미지는 인증이 기본 활성화 → API 키 필요)
        status, _ = http_request(f"{ctx.endpoint}/v1/projects?limit=1", headers)
        if status in (401, 403):
            return ConnectionResult("ERROR", "인증 실패: Phoenix 가 인증을 사용합니다. API 키(또는 시스템 키)를 입력하세요."
                                    if not ctx.secret else "인증 실패: API 키를 확인하세요.")
        if status >= 400:
            return ConnectionResult("ERROR", f"Phoenix 응답 오류 HTTP {status}")
        return ConnectionResult("CONNECTED", "Phoenix 연결 성공(REST API 인증 확인)")

    def collect(self, ctx: IntegrationContext) -> tuple[IngestResult, bytes]:
        """GET /v1/projects/{project}/spans (Phoenix REST API) — 최근 N시간 span 의 지연·오류·토큰을 집계한다."""
        headers = {"Authorization": f"Bearer {ctx.secret}"} if ctx.secret else {}
        project = urllib.parse.quote(ctx.config.get("phoenix_project") or "default", safe="")
        hours = float(ctx.config.get("collect_hours") or 24)
        start = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        spans, cursor = [], None
        for _ in range(20):  # 최대 20,000 span
            q = {"limit": 1000, "start_time": start}
            if cursor:
                q["cursor"] = cursor
            data = http_json(f"{ctx.endpoint}/v1/projects/{project}/spans?{urllib.parse.urlencode(q)}", headers, timeout=60)
            spans.extend(data.get("data") or [])
            cursor = data.get("next_cursor")
            if not cursor:
                break
        result = summarize_spans(spans)
        raw = json.dumps({"project": ctx.config.get("phoenix_project") or "default", "since": start,
                          "span_count": len(spans), "summary": result.summary}, ensure_ascii=False).encode()
        return result, raw

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        result = parse_standard_ai_json(files, "phoenix")
        template = ctx.config.get("trace_url_template")
        if template:
            for c in result.ai_cases:
                if c.trace_ref and not c.trace_ref.startswith("http"):
                    c.trace_ref = template.format(endpoint=ctx.endpoint, project=urllib.parse.quote(
                        ctx.config.get("phoenix_project") or "default"), trace_id=urllib.parse.quote(c.trace_ref))
        return result


class LangSmithAdapter(ToolAdapter):
    tool_type = "LANGSMITH"
    display_name = "LangSmith"
    category = "OBSERVABILITY"
    result_kind = KIND_AI
    capabilities = frozenset({CONNECTION_TEST, IMPORT})
    import_extensions = (".json",)
    needs_endpoint = True
    config_fields = [
        ConfigField("api_key", "API 키", "secret", required=True),
        ConfigField("trace_url_template", "Trace 링크 템플릿", "text", help="예: https://smith.langchain.com/o/.../r/{trace_id}"),
    ]
    description = "LangSmith 연결 확인과 평가 결과(표준 JSON) 가져오기. Phoenix 와 중복 도입 시 주 관측 도구를 지정"
    license_note = "상용 SaaS(무료 플랜 있음)·Self-hosted 는 Enterprise. 폐쇄망 무료 운영 불가 → 선택 연계"
    docs_url = "https://www.langchain.com/langsmith"

    def test_connection(self, ctx: IntegrationContext) -> ConnectionResult:
        if not ctx.secret:
            return ConnectionResult("NOT_CONFIGURED", "API 키가 필요합니다.")
        status, _ = http_request(f"{ctx.endpoint}/api/v1/sessions?limit=1", {"x-api-key": ctx.secret})
        if status in (401, 403):
            return ConnectionResult("ERROR", "인증 실패: API 키를 확인하세요.")
        if status >= 400:
            return ConnectionResult("ERROR", f"LangSmith 응답 오류 HTTP {status}")
        return ConnectionResult("CONNECTED", "LangSmith 연결 성공")

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        result = parse_standard_ai_json(files, "langsmith")
        template = ctx.config.get("trace_url_template")
        if template:
            for c in result.ai_cases:
                if c.trace_ref and not c.trace_ref.startswith("http"):
                    c.trace_ref = template.format(trace_id=urllib.parse.quote(c.trace_ref))
        return result


def _attr(attrs: dict, dotted: str):
    if not isinstance(attrs, dict):
        return None
    if dotted in attrs:
        return attrs[dotted]
    cur = attrs
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _ts(value: str | None):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def summarize_spans(spans: list[dict]) -> IngestResult:
    """Phoenix span 목록 → 운영 품질 측정값. 원문(prompt/response)은 저장하지 않는다."""
    result = IngestResult(kind=KIND_METRICS)
    if not spans:
        result.warnings.append("수집 기간에 span 이 없습니다.")
        result.summary = {"spans": 0}
        return result
    errors = sum(1 for s in spans if (s.get("status_code") or "").upper() == "ERROR")
    llm = [s for s in spans if (s.get("span_kind") or "").upper() == "LLM"]
    roots = [s for s in spans if not s.get("parent_id")]
    basis = llm or roots or spans
    latencies = []
    for s in basis:
        a, b = _ts(s.get("start_time")), _ts(s.get("end_time"))
        if a and b:
            latencies.append((b - a).total_seconds() * 1000)
    latencies.sort()
    result.measurements.append(MeasurementResult("AI_ERROR_RATE", round(errors * 100.0 / len(spans), 4), errors, len(spans),
                                                 formula="Phoenix span status_code=ERROR ÷ 전체 span × 100"))
    if latencies:
        p95 = latencies[max(0, -(-95 * len(latencies) // 100) - 1)]
        result.measurements.append(MeasurementResult(
            "AI_LATENCY_P95_MS", round(p95, 2),
            formula=f"Phoenix {'LLM' if llm else 'root'} span 지연시간 P95(nearest-rank, n={len(latencies)})"))
    tokens = [t for t in (_attr(s.get("attributes") or {}, "llm.token_count.total") for s in llm) if isinstance(t, (int, float))]
    if tokens:
        result.measurements.append(MeasurementResult("AI_TOKENS_PER_QUERY", round(sum(tokens) / len(tokens), 2), sum(tokens),
                                                     len(tokens), formula="Phoenix LLM span llm.token_count.total 평균"))
    kinds: dict[str, int] = {}
    for s in spans:
        kinds[s.get("span_kind") or "UNKNOWN"] = kinds.get(s.get("span_kind") or "UNKNOWN", 0) + 1
    result.summary = {"spans": len(spans), "traces": len({(s.get("context") or {}).get("trace_id") for s in spans}),
                      "errors": errors, "llm_spans": len(llm), "by_kind": kinds,
                      "latency_ms": {"p50": latencies[len(latencies) // 2] if latencies else None,
                                     "max": latencies[-1] if latencies else None}}
    return result
