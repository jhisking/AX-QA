"""도구 결과 파서(어댑터) 단위 테스트 — 원본 결과를 공통 모델로 정확히 변환하는지 확인."""
import pytest

from axqa.integrations import registry
from axqa.integrations.base import AdapterError, IntegrationContext
from axqa.security.masking import mask, sanitize_url

from .conftest import FIXTURES

CTX = IntegrationContext({"endpoint": ""}, {}, None, None)


def parse(tool, *names):
    return registry.get(tool).parse(CTX, [FIXTURES / n for n in names])


def test_junit():
    r = parse("GENERIC_JUNIT", "junit.xml")
    assert [t.status for t in r.tests] == ["PASS", "FAIL", "SKIPPED", "PASS"]
    assert r.tests[1].external_id == "login.spec::잘못된 비밀번호"
    assert "expected 401" in r.tests[1].error
    assert r.summary["failed"] == 1 and r.summary["skipped"] == 1


def test_playwright_json():
    r = parse("PLAYWRIGHT", "playwright-report.json")
    assert r.tool_version == "1.49.0"
    assert [(t.name, t.status, t.browser) for t in r.tests] == [("has title", "PASS", "chromium"), ("search works", "FAIL", "chromium")]


def test_promptfoo():
    r = parse("PROMPTFOO", "promptfoo-results.json")
    assert r.tool_version == "0.103.0" and r.external_run_id == "eval-abc-2026"
    assert len(r.ai_cases) == 3 and [c.passed for c in r.ai_cases] == [True, False, False]
    faith = [m for c in r.ai_cases for m in c.metrics if m.metric_code == "FAITHFULNESS"]
    assert len(faith) == 2 and faith[0].method == "LLM_JUDGE"
    assert "pii" in r.ai_cases[2].tags


def test_k6_legacy_summary_export():
    r = parse("K6", "k6-summary-export.json")
    m = {x.metric_code: x for x in r.measurements}
    assert m["PERF_P95_MS"].value == 812.7
    assert m["PERF_ERROR_RATE"].value == 1.0 and m["PERF_ERROR_RATE"].denominator == 300
    assert round(m["PERF_CHECK_PASS_RATE"].value, 2) == 98.67
    # 레거시 형식: false = 통과
    assert all(t["ok"] for t in r.summary["thresholds"])


def test_k6_handle_summary():
    r = parse("K6", "k6-handle-summary.json")
    m = {x.metric_code: x.value for x in r.measurements}
    assert m["PERF_P95_MS"] == 2500 and m["PERF_ERROR_RATE"] == 10.0
    assert r.summary["thresholds_failed"] == 1


def test_zap_json_and_xml():
    r = parse("ZAP", "zap-report.json", "zap-report.xml")
    sev = sorted(f.severity for f in r.findings)
    assert sev == ["HIGH", "LOW", "LOW", "MEDIUM"]
    xss = next(f for f in r.findings if f.severity == "HIGH")
    assert xss.cwe == "CWE-79"
    assert "SECRET123" not in xss.location and "token=%2A%2A%2A" in xss.location
    assert r.tool_version == "2.14.0" or r.tool_version == "2.15.0"


def test_deepeval():
    r = parse("DEEPEVAL", "deepeval-run.json")
    assert [c.passed for c in r.ai_cases] == [True, False]
    codes = {m.metric_code for c in r.ai_cases for m in c.metrics}
    assert {"FAITHFULNESS", "ANSWER_RELEVANCY", "CONTEXT_RECALL", "HALLUCINATION_RATE"} <= codes
    assert r.ai_meta["judge_model"] == "qwen2.5:14b (Ollama)"


def test_great_expectations():
    r = parse("GREAT_EXPECTATIONS", "gx-validation.json")
    m = r.measurements[0]
    assert m.metric_code == "DATA_VALIDATION_PASS_RATE" and m.value == 75.0 and (m.numerator, m.denominator) == (3, 4)
    assert r.summary["suites"][0]["failed_expectations"][0]["column"] == "email"
    assert r.tool_version == "1.3.0"


def test_standard_ai_json():
    r = parse("GENERIC_AI_JSON", "ai-standard.json")
    assert r.ai_meta["model_name"] == "exaone-3.5"
    assert r.ai_cases[1].tags == ["unauthorized_action"]
    assert {m.metric_code for c in r.ai_cases for m in c.metrics} == {"FAITHFULNESS", "AGENT_TASK_SUCCESS"}


def test_wrong_format_is_clear_error():
    with pytest.raises(AdapterError):
        parse("PROMPTFOO", "junit.xml")
    with pytest.raises(AdapterError):
        parse("K6", "promptfoo-results.json")


def test_masking():
    m = mask("홍길동 hong@corp.kr 010-1234-5678 주민 900101-1234567 password=abc123 key sk-abcdefghijklmnop1234")
    assert "hong@corp.kr" not in m.text and "010-1234-5678" not in m.text and "900101-1234567" not in m.text
    assert "abc123" not in m.text and "sk-abcdefghijklmnop1234" not in m.text
    assert m.total >= 5
    assert sanitize_url("https://u:p@host/x?token=abc&page=2") == "https://host/x?token=%2A%2A%2A&page=2"
