"""외부 도구 어댑터 공통 인터페이스(명세 2.1 어댑터 패턴).

새 도구를 추가하는 방법
1) ToolAdapter 를 상속한 클래스를 integrations/<tool>.py 에 만든다.
2) capabilities 에 지원 기능만 넣는다(연결 테스트/실행/수집/가져오기). 지원하지 않는 기능은
   화면에서 버튼이 비활성화된다 — 가짜 동작을 만들지 않는다(명세 0장 규칙 11).
3) parse()/collect() 는 도구별 결과를 IngestResult(공통 모델)로 변환만 한다. DB 저장은
   services/ingest.py 가 공통으로 처리한다.
4) integrations/registry.py 의 ADAPTERS 에 등록하고 docs/integrations/<tool>.md 를 작성한다.
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 기능 코드
CONNECTION_TEST = "connection_test"
RUN = "run"            # 러너에서 CLI 실행 후 결과 파일 수집
COLLECT = "collect"    # API로 결과 수집
IMPORT = "import"      # 결과 파일 업로드 가져오기

# 결과 종류 → services/ingest.py 저장 방식
KIND_TEST = "TEST"
KIND_AI = "AI"
KIND_SCAN = "SCAN"
KIND_METRICS = "METRICS"


@dataclass
class ConfigField:
    name: str
    label: str
    type: str = "text"        # text, url, secret, path, select, number
    required: bool = False
    help: str = ""
    default: Any = None
    options: list[str] = field(default_factory=list)


@dataclass
class ConnectionResult:
    status: str               # CONNECTED, ERROR, NOT_CONFIGURED
    message: str
    version: str | None = None


@dataclass
class RunSpec:
    argv: list[str]
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)
    result_files: list[str] = field(default_factory=list)  # output_dir 기준 상대 경로


@dataclass
class TestCaseResult:
    name: str
    status: str               # PASS, FAIL, BLOCKED, SKIPPED, NOT_RUN, ERROR
    external_id: str | None = None
    duration_ms: int | None = None
    error: str | None = None
    browser: str | None = None


@dataclass
class AIMetricResult:
    name: str                 # 도구의 원래 지표 이름
    score: float | None
    threshold: float | None = None
    passed: bool | None = None
    reason: str | None = None
    method: str = "RULE"      # RULE, LLM_JUDGE
    metric_code: str | None = None  # 플랫폼 지표 코드로 매핑된 경우


@dataclass
class AICaseResult:
    case_key: str
    passed: bool | None
    input_text: str | None = None
    output_text: str | None = None
    expected_text: str | None = None
    metrics: list[AIMetricResult] = field(default_factory=list)
    trace_ref: str | None = None
    tags: list[str] = field(default_factory=list)   # attack(레드팀 공격), pii, unauthorized_action 등 위험 분류
    latency_ms: float | None = None   # 응답 지연(운영 품질)
    cost: float | None = None         # 질의 1건 모델 비용(공급자 단위, 예: USD)
    tokens: int | None = None         # 사용 토큰 수
    # RAG 검색 품질(명세 5.4): 검색 순위대로의 문서 ID, 기대 문서, 답변이 인용한 출처
    retrieved_sources: list[str] = field(default_factory=list)
    expected_sources: list[str] = field(default_factory=list)
    cited_sources: list[str] = field(default_factory=list)
    should_refuse: bool | None = None   # 거절해야 하는 요청인지
    refused: bool | None = None         # 실제로 거절했는지
    agent: dict | None = None           # Agent 실행 trace(명세 5.5): steps, expected_tools, max_steps …


@dataclass
class FindingResult:
    fingerprint: str
    title: str
    severity: str             # CRITICAL, HIGH, MEDIUM, LOW, INFO
    rule_id: str | None = None
    confidence: str | None = None
    cwe: str | None = None
    location: str | None = None
    evidence: str | None = None
    solution: str | None = None


@dataclass
class MeasurementResult:
    metric_code: str
    value: float
    numerator: float | None = None
    denominator: float | None = None
    formula: str | None = None


@dataclass
class IngestResult:
    kind: str
    tool_version: str | None = None
    external_run_id: str | None = None
    commit_sha: str | None = None
    tests: list[TestCaseResult] = field(default_factory=list)
    ai_cases: list[AICaseResult] = field(default_factory=list)
    ai_meta: dict = field(default_factory=dict)          # model_name, provider, judge_model 등
    findings: list[FindingResult] = field(default_factory=list)
    measurements: list[MeasurementResult] = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    complete_scan: bool = True    # 전체 점검이면 이번에 안 나온 기존 취약점을 RESOLVED 처리


@dataclass
class IntegrationContext:
    integration: dict
    config: dict
    secret: str | None
    environment: dict | None
    output_dir: Path | None = None

    @property
    def endpoint(self) -> str:
        return (self.integration.get("endpoint") or "").rstrip("/")


class AdapterError(Exception):
    """도구 연계 오류. message 는 사용자에게 그대로 보여도 되는 내용만 담는다."""


class ToolAdapter:
    tool_type: str = ""
    display_name: str = ""
    category: str = ""                 # FUNCTIONAL, AI, CODE, PERFORMANCE, SECURITY, DATA, OBSERVABILITY
    result_kind: str = KIND_TEST
    capabilities: frozenset[str] = frozenset()
    config_fields: list[ConfigField] = []
    import_extensions: tuple[str, ...] = ()
    needs_endpoint: bool = False
    license_note: str = ""
    docs_url: str = ""
    description: str = ""

    def describe(self) -> dict:
        return {
            "tool_type": self.tool_type, "display_name": self.display_name, "category": self.category,
            "result_kind": self.result_kind, "capabilities": sorted(self.capabilities),
            "config_fields": [f.__dict__ for f in self.config_fields],
            "import_extensions": list(self.import_extensions), "needs_endpoint": self.needs_endpoint,
            "license_note": self.license_note, "docs_url": self.docs_url, "description": self.description,
        }

    def missing_config(self, ctx: IntegrationContext, for_capability: str) -> list[str]:
        missing = []
        if self.needs_endpoint and for_capability in (CONNECTION_TEST, COLLECT) and not ctx.endpoint:
            missing.append("endpoint")
        for f in self.config_fields:
            if f.required and f.type != "secret" and not ctx.config.get(f.name):
                if for_capability == IMPORT:
                    continue
                missing.append(f.name)
        return missing

    # 하위 클래스가 지원 기능에 맞게 구현한다.
    def test_connection(self, ctx: IntegrationContext) -> ConnectionResult:
        raise NotImplementedError

    def build_run(self, ctx: IntegrationContext) -> RunSpec:
        raise NotImplementedError

    def version_command(self, ctx: IntegrationContext) -> list[str] | None:
        return None

    def collect(self, ctx: IntegrationContext) -> tuple[IngestResult, bytes]:
        """(결과, 원본 응답 바이트) — 원본은 증적으로 보존한다."""
        raise NotImplementedError

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        raise NotImplementedError


# ---------- HTTP 헬퍼 ----------
def http_request(url: str, headers: dict | None = None, method: str = "GET", data: bytes | None = None,
                 timeout: int = 20, verify_tls: bool = True) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    ctx = None
    if url.startswith("https") and not verify_tls:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() if exc.fp else b""
    except urllib.error.URLError as exc:
        raise AdapterError(f"연결 실패: {exc.reason}") from None
    except (TimeoutError, OSError) as exc:
        raise AdapterError(f"연결 실패: {exc}") from None


def http_json(url: str, headers: dict | None = None, timeout: int = 20, verify_tls: bool = True) -> Any:
    status, body = http_request(url, headers=headers, timeout=timeout, verify_tls=verify_tls)
    if status == 401 or status == 403:
        raise AdapterError(f"인증 실패(HTTP {status}): 토큰/권한을 확인하세요.")
    if status >= 400:
        raise AdapterError(f"HTTP {status} 오류: {body[:200].decode('utf-8', 'ignore')}")
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        raise AdapterError("JSON 응답이 아닙니다.") from None


def load_json_file(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise AdapterError(f"{path.name}: JSON 형식이 아닙니다({exc}).") from None


def pct(num: float, den: float) -> float:
    return round(num * 100.0 / den, 4) if den else 0.0
