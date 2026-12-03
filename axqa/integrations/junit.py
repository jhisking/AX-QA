"""JUnit XML 공통 파서 + 범용 JUnit 어댑터 + Tricentis Tosca 어댑터.

JUnit XML 은 Playwright, Tosca(CI 실행 결과 내보내기), Jest, pytest, Selenium 등
대부분의 테스트 도구가 지원하는 사실상 표준 형식이다.
"""
from __future__ import annotations

from pathlib import Path

from defusedxml import ElementTree as ET

from .base import (IMPORT, KIND_TEST, AdapterError, ConfigField, IngestResult, IntegrationContext,
                   TestCaseResult, ToolAdapter)


def parse_junit(path: Path) -> tuple[list[TestCaseResult], dict]:
    try:
        root = ET.parse(str(path)).getroot()
    except ET.ParseError as exc:
        raise AdapterError(f"{path.name}: JUnit XML 형식이 아닙니다({exc}).") from None
    suites = [root] if root.tag == "testsuite" else root.findall(".//testsuite")
    results: list[TestCaseResult] = []
    for suite in suites:
        suite_name = suite.get("name") or ""
        for case in suite.findall("testcase"):
            name = case.get("name") or "(이름 없음)"
            classname = case.get("classname") or ""
            try:
                duration = int(float(case.get("time") or 0) * 1000)
            except ValueError:
                duration = None
            status, error = "PASS", None
            failure = case.find("failure")
            err = case.find("error")
            skipped = case.find("skipped")
            if failure is not None:
                status = "FAIL"
                error = (failure.get("message") or "") + "\n" + (failure.text or "")
            elif err is not None:
                status = "ERROR"
                error = (err.get("message") or "") + "\n" + (err.text or "")
            elif skipped is not None:
                status = "SKIPPED"
            results.append(TestCaseResult(
                name=name,
                external_id=f"{classname}::{name}" if classname else name,
                status=status,
                duration_ms=duration,
                error=error.strip()[:4000] if error else None,
                browser=suite_name if suite_name and suite_name != classname else None,
            ))
    if not suites:
        raise AdapterError(f"{path.name}: testsuite 요소가 없습니다.")
    summary = {
        "tests": len(results),
        "passed": sum(r.status == "PASS" for r in results),
        "failed": sum(r.status == "FAIL" for r in results),
        "errors": sum(r.status == "ERROR" for r in results),
        "skipped": sum(r.status == "SKIPPED" for r in results),
    }
    return results, summary


class GenericJUnitAdapter(ToolAdapter):
    tool_type = "GENERIC_JUNIT"
    display_name = "JUnit XML (범용)"
    category = "FUNCTIONAL"
    result_kind = KIND_TEST
    capabilities = frozenset({IMPORT})
    import_extensions = (".xml",)
    description = "JUnit XML 을 출력하는 모든 테스트 도구(Jest, pytest, Selenium, Postman/Newman 등)의 결과 가져오기"
    license_note = "형식 표준(라이선스 무관)"

    def parse(self, ctx: IntegrationContext, files: list[Path]) -> IngestResult:
        result = IngestResult(kind=KIND_TEST)
        for f in files:
            tests, summary = parse_junit(f)
            result.tests.extend(tests)
            for k, v in summary.items():
                result.summary[k] = result.summary.get(k, 0) + v
        return result


class ToscaAdapter(GenericJUnitAdapter):
    tool_type = "TOSCA"
    display_name = "Tricentis Tosca"
    category = "FUNCTIONAL"
    capabilities = frozenset({IMPORT})
    config_fields = [
        ConfigField("workspace_url", "Tosca 결과 화면 URL(선택)", "url", help="상세 결과로 이동할 링크"),
    ]
    description = ("Tosca CI 실행 결과(JUnit XML 내보내기)를 가져온다. Tosca Server API 직접 연계는 "
                   "라이선스·버전별 지원 범위 확인 후 확장 예정(명세 2.2.1, 18장 MVP 제외).")
    license_note = "상용 라이선스 필요. 결과 파일 연계는 추가 라이선스 없이 가능."
    docs_url = "https://www.tricentis.com/products/automate-continuous-testing-tosca"
