"""SonarQube 정적 분석 결과 연계(명세 2.2.7).

Web API 사용:
- GET /api/server/version                     서버 버전
- GET /api/authentication/validate            토큰 유효성
- GET /api/qualitygates/project_status        Quality Gate 상태
- GET /api/measures/component                 bugs, vulnerabilities, coverage 등
- GET /api/project_analyses/search            분석 커밋(revision) — 버전에 따라 없을 수 있음
인증: 사용자 토큰을 Basic 인증 사용자명으로 전달(모든 지원 버전 호환).
Webhook: SonarQube 프로젝트 Webhook URL 을 /api/v1/webhooks/sonarqube/<연계ID> 로 등록하면
분석 완료 시 자동으로 수집 작업이 등록된다.
"""
from __future__ import annotations

import base64
import json
import urllib.parse

from .base import (COLLECT, CONNECTION_TEST, KIND_METRICS, AdapterError, ConfigField, ConnectionResult,
                   IngestResult, IntegrationContext, MeasurementResult, ToolAdapter, http_json, http_request)

MEASURE_MAP = {
    "bugs": "CODE_BUGS",
    "vulnerabilities": "CODE_VULNERABILITIES",
    "coverage": "CODE_COVERAGE",
    "duplicated_lines_density": "CODE_DUPLICATION",
}
EXTRA_MEASURES = ["code_smells", "security_hotspots", "ncloc"]


class SonarQubeAdapter(ToolAdapter):
    tool_type = "SONARQUBE"
    display_name = "SonarQube"
    category = "CODE"
    result_kind = KIND_METRICS
    capabilities = frozenset({CONNECTION_TEST, COLLECT})
    needs_endpoint = True
    config_fields = [
        ConfigField("project_key", "SonarQube 프로젝트 키", "text", required=True),
        ConfigField("branch", "브랜치", "text", help="Community Edition 은 비워둠(기본 브랜치)"),
        ConfigField("token", "사용자 토큰", "secret", help="Analysis/User 토큰. 암호화 저장"),
        ConfigField("verify_tls", "TLS 인증서 검증", "select", default="true", options=["true", "false"]),
        ConfigField("webhook_secret", "Webhook 비밀값(선택)", "text",
                    help="SonarQube Webhook 의 Secret 과 같은 값. 설정 시 /api/v1/webhooks/sonarqube/<연계ID> 로 자동 수집"),
    ]
    description = "Quality Gate·버그·취약점·커버리지·중복률 수집. 플랫폼 품질 게이트와 별개 입력값으로 사용"
    license_note = "Community Edition: LGPL-3.0 (무료). 브랜치 분석 등은 상용 에디션"
    docs_url = "https://www.sonarsource.com/products/sonarqube/"

    def _headers(self, ctx: IntegrationContext) -> dict:
        if not ctx.secret:
            return {}
        token = base64.b64encode(f"{ctx.secret}:".encode()).decode()
        return {"Authorization": f"Basic {token}"}

    def _verify(self, ctx: IntegrationContext) -> bool:
        return str(ctx.config.get("verify_tls", "true")).lower() != "false"

    def test_connection(self, ctx: IntegrationContext) -> ConnectionResult:
        status, body = http_request(f"{ctx.endpoint}/api/server/version", self._headers(ctx),
                                    verify_tls=self._verify(ctx))
        if status >= 400:
            return ConnectionResult("ERROR", f"서버 응답 오류 HTTP {status}")
        version = body.decode("utf-8", "ignore").strip()[:40]
        if ctx.secret:
            valid = http_json(f"{ctx.endpoint}/api/authentication/validate", self._headers(ctx),
                              verify_tls=self._verify(ctx))
            if not valid.get("valid"):
                return ConnectionResult("ERROR", "토큰이 유효하지 않습니다.", version)
        key = ctx.config.get("project_key")
        if key:
            q = urllib.parse.urlencode({"projectKey": key})
            st, _ = http_request(f"{ctx.endpoint}/api/qualitygates/project_status?{q}", self._headers(ctx),
                                 verify_tls=self._verify(ctx))
            if st == 404:
                return ConnectionResult("ERROR", f"프로젝트 키 '{key}' 를 찾을 수 없습니다.", version)
            if st >= 400:
                return ConnectionResult("ERROR", f"프로젝트 조회 실패 HTTP {st} (권한 확인)", version)
        return ConnectionResult("CONNECTED", f"SonarQube {version} 연결 성공", version)

    def collect(self, ctx: IntegrationContext) -> tuple[IngestResult, bytes]:
        key = ctx.config.get("project_key")
        if not key:
            raise AdapterError("project_key 설정이 필요합니다.")
        params = {"projectKey": key}
        branch = ctx.config.get("branch")
        if branch:
            params["branch"] = branch
        h, v = self._headers(ctx), self._verify(ctx)
        gate = http_json(f"{ctx.endpoint}/api/qualitygates/project_status?{urllib.parse.urlencode(params)}", h, verify_tls=v)
        mparams = {"component": key, "metricKeys": ",".join([*MEASURE_MAP, *EXTRA_MEASURES])}
        if branch:
            mparams["branch"] = branch
        measures = http_json(f"{ctx.endpoint}/api/measures/component?{urllib.parse.urlencode(mparams)}", h, verify_tls=v)
        revision = None
        try:
            analyses = http_json(
                f"{ctx.endpoint}/api/project_analyses/search?{urllib.parse.urlencode({'project': key, 'ps': 1})}",
                h, verify_tls=v)
            if analyses.get("analyses"):
                revision = analyses["analyses"][0].get("revision")
        except AdapterError:
            pass
        version = None
        try:
            st, body = http_request(f"{ctx.endpoint}/api/server/version", h, verify_tls=v)
            version = body.decode().strip()[:40] if st < 400 else None
        except AdapterError:
            pass
        raw = json.dumps({"quality_gate": gate, "measures": measures, "revision": revision}, ensure_ascii=False).encode()
        return parse_payload(gate, measures, revision, version), raw


def parse_payload(gate: dict, measures: dict, revision: str | None, version: str | None) -> IngestResult:
    result = IngestResult(kind=KIND_METRICS, tool_version=version, commit_sha=revision)
    status = (gate.get("projectStatus") or {}).get("status")
    if status and status != "NONE":
        result.measurements.append(MeasurementResult(
            "CODE_QUALITY_GATE", 1.0 if status == "OK" else 0.0,
            formula=f"SonarQube Quality Gate = {status}"))
    values = {}
    for m in (measures.get("component") or {}).get("measures") or []:
        try:
            values[m["metric"]] = float(m.get("value"))
        except (TypeError, ValueError, KeyError):
            continue
    for metric, code in MEASURE_MAP.items():
        if metric in values:
            result.measurements.append(MeasurementResult(code, values[metric], formula=f"SonarQube {metric}"))
    result.summary = {"quality_gate": status, "measures": values,
                      "conditions": (gate.get("projectStatus") or {}).get("conditions", [])}
    if not result.measurements:
        result.warnings.append("수집된 측정값이 없습니다. 분석이 한 번 이상 실행되었는지 확인하세요.")
    return result
