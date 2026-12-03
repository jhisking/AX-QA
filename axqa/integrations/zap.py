"""OWASP ZAP 동적 보안 점검 연계(명세 2.2.9).

- 연결 테스트/수집: ZAP API (GET /JSON/core/view/version/, /JSON/core/view/alerts/?baseurl=)
- 실행: `zap.sh -cmd -quickurl <대상> -quickout <output>/zap-report.json`
- 가져오기: ZAP 전통 JSON 리포트(site[].alerts[]) 또는 XML 리포트
ZAP 위험도(riskcode)는 High/Medium/Low/Informational 이며 Critical 단계가 없다.
운영 서비스 스캔은 명시적 승인과 범위 제한이 필요하다.
"""
from __future__ import annotations

import hashlib
import json
import urllib.parse
from pathlib import Path

from defusedxml import ElementTree as ET

from ..security.masking import mask_text, sanitize_url
from .base import (COLLECT, CONNECTION_TEST, IMPORT, KIND_SCAN, RUN, AdapterError, ConfigField,
                   ConnectionResult, FindingResult, IngestResult, IntegrationContext, RunSpec, ToolAdapter,
                   http_json, load_json_file)

RISK = {"3": "HIGH", "2": "MEDIUM", "1": "LOW", "0": "INFO",
        "high": "HIGH", "medium": "MEDIUM", "low": "LOW", "informational": "INFO", "info": "INFO"}


class ZapAdapter(ToolAdapter):
    tool_type = "ZAP"
    display_name = "OWASP ZAP"
    category = "SECURITY"
    result_kind = KIND_SCAN
    capabilities = frozenset({CONNECTION_TEST, COLLECT, RUN, IMPORT})
    import_extensions = (".json", ".xml")
    needs_endpoint = True
    config_fields = [
        ConfigField("target_url", "점검 대상 URL", "url", required=True, help="승인된 테스트 환경만 입력"),
        ConfigField("api_key", "ZAP API 키", "secret"),
        ConfigField("workspace", "ZAP 설치 폴더(실행 시)", "path", help="zap.sh 가 있는 폴더. API 수집만 하면 비움"),
        ConfigField("executable", "실행 파일", "text", default="zap.sh"),
        ConfigField("scan_approved", "점검 대상 승인 여부", "select", default="false", options=["false", "true"],
                    help="보안 담당자 승인 후 true. false 면 실행 차단"),
    ]
    description = "DAST 취약점(위험도·CWE·URL·증거) 수집. 재점검 시 사라진 취약점은 자동 해결 처리"
    license_note = "Apache-2.0 (무료)"
    docs_url = "https://www.zaproxy.org/"

    def missing_config(self, ctx, for_capability):
        missing = super().missing_config(ctx, for_capability)
        if for_capability == RUN and "endpoint" in missing:
            missing.remove("endpoint")
        if for_capability == RUN and not ctx.config.get("workspace"):
            missing.append("workspace")
        return missing

    def _headers(self, ctx: IntegrationContext) -> dict:
        return {"X-ZAP-API-Key": ctx.secret} if ctx.secret else {}

    def test_connection(self, ctx: IntegrationContext) -> ConnectionResult:
        data = http_json(f"{ctx.endpoint}/JSON/core/view/version/", self._headers(ctx))
        version = data.get("version")
        return ConnectionResult("CONNECTED", f"ZAP {version} 연결 성공", version)

    def collect(self, ctx: IntegrationContext) -> tuple[IngestResult, bytes]:
        target = ctx.config.get("target_url")
        q = urllib.parse.urlencode({"baseurl": target})
        data = http_json(f"{ctx.endpoint}/JSON/core/view/alerts/?{q}", self._headers(ctx), timeout=120)
        version = None
        try:
            version = http_json(f"{ctx.endpoint}/JSON/core/view/version/", self._headers(ctx)).get("version")
        except AdapterError:
            pass
        result = IngestResult(kind=KIND_SCAN, tool_version=version)
        for a in data.get("alerts", []):
            result.findings.append(_finding(
                plugin=a.get("pluginId"), name=a.get("name") or a.get("alert"), risk=a.get("risk"),
                confidence=a.get("confidence"), cwe=a.get("cweid"), url=a.get("url"), param=a.get("param"),
                evidence=a.get("evidence"), solution=a.get("solution"),
            ))
        result.summary = _summary(result)
        return result, json.dumps(data, ensure_ascii=False).encode()

    def build_run(self, ctx: IntegrationContext) -> RunSpec:
        if str(ctx.config.get("scan_approved")).lower() != "true":
            raise AdapterError("점검 대상이 승인되지 않았습니다(scan_approved=true 필요).")
        target = ctx.config.get("target_url") or ""
        if not target.startswith(("http://", "https://")):
            raise AdapterError("target_url 은 http(s) URL 이어야 합니다.")
        exe = ctx.config.get("executable") or "zap.sh"
        return RunSpec(
            argv=[exe, "-cmd", "-quickurl", target, "-quickout", str(ctx.output_dir / "zap-report.json"), "-quickprogress"],
            cwd=Path(ctx.config["workspace"]), result_files=["zap-report.json"],
        )

    def version_command(self, ctx: IntegrationContext) -> list[str] | None:
        if not ctx.config.get("workspace"):
            return None
        return [ctx.config.get("executable") or "zap.sh", "-cmd", "-version"]

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        result = IngestResult(kind=KIND_SCAN)
        for f in files:
            if f.suffix.lower() == ".xml":
                version = _parse_xml(f, result)
            else:
                version = _parse_json(f, result)
            result.tool_version = version or result.tool_version
        result.summary = _summary(result)
        return result


def _finding(plugin, name, risk, confidence, cwe, url, param, evidence, solution) -> FindingResult:
    location = sanitize_url(url)
    if param:
        location += f" [param={param}]"
    fp = hashlib.sha256(f"{plugin}|{name}|{location}".encode()).hexdigest()[:40]
    cwe_s = str(cwe) if cwe not in (None, "", "-1", -1, "0", 0) else None
    return FindingResult(
        fingerprint=fp, title=name or "(이름 없음)", severity=RISK.get(str(risk).split(" ")[0].lower(), "INFO"),
        rule_id=str(plugin) if plugin is not None else None, confidence=confidence,
        cwe=f"CWE-{cwe_s}" if cwe_s else None, location=location[:1000],
        evidence=mask_text(evidence)[:2000] if evidence else None, solution=_strip(solution),
    )


def _strip(text):
    if not text:
        return None
    import re
    return re.sub(r"<[^>]+>", " ", text).strip()[:2000]


def _parse_json(path: Path, result: IngestResult) -> str | None:
    data = load_json_file(path)
    sites = data.get("site") if isinstance(data, dict) else None
    if not isinstance(sites, list):
        raise AdapterError(f"{path.name}: ZAP JSON 리포트 형식이 아닙니다(site 없음).")
    for site in sites:
        for a in site.get("alerts", []):
            instances = a.get("instances") or [{}]
            for inst in instances:
                result.findings.append(_finding(
                    plugin=a.get("pluginid"), name=a.get("name") or a.get("alert"),
                    risk=a.get("riskcode"), confidence=a.get("confidence"), cwe=a.get("cweid"),
                    url=inst.get("uri") or site.get("@name"), param=inst.get("param"),
                    evidence=inst.get("evidence"), solution=a.get("solution"),
                ))
    return data.get("@version")


def _parse_xml(path: Path, result: IngestResult) -> str | None:
    try:
        root = ET.parse(str(path)).getroot()
    except ET.ParseError as exc:
        raise AdapterError(f"{path.name}: XML 형식 오류({exc})") from None
    for site in root.findall("site"):
        for item in site.findall("./alerts/alertitem"):
            def t(tag):
                el = item.find(tag)
                return el.text if el is not None else None
            instances = item.findall("./instances/instance") or [None]
            for inst in instances:
                def it(tag):
                    if inst is None:
                        return None
                    el = inst.find(tag)
                    return el.text if el is not None else None
                result.findings.append(_finding(
                    plugin=t("pluginid"), name=t("name") or t("alert"), risk=t("riskcode"),
                    confidence=t("confidence"), cwe=t("cweid"), url=it("uri") or site.get("name"),
                    param=it("param"), evidence=it("evidence"), solution=t("solution"),
                ))
    return root.get("version")


def _summary(result: IngestResult) -> dict:
    counts: dict[str, int] = {}
    for f in result.findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    return {"findings": len(result.findings), "by_severity": counts}
