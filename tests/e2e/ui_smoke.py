"""브라우저 E2E 스모크 테스트: 실제 서버에 접속해 주요 화면을 순회하고 콘솔 오류가 없는지 확인한다.

사용법:  python tests/e2e/ui_smoke.py http://127.0.0.1:8080 <초기 관리자 비밀번호> [스크린샷 폴더]
(Python playwright 와 Chromium 필요. CI 에서 실행된다.)
"""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
NEW_PW = "E2e!Qa2026Pass"


def main(base: str, initial_pw: str, shots: Path | None) -> int:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900}, locale="ko-KR")
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        def shot(name):
            if shots:
                shots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(shots / f"{name}.png"), full_page=True)

        page.goto(base)
        page.fill("#username", "admin")
        page.fill("#password", initial_pw)
        shot("01-login")
        page.click("button[type=submit]")
        page.wait_for_selector("#pw-form")
        page.fill("#cur", initial_pw)
        page.fill("#new1", NEW_PW)
        page.fill("#new2", NEW_PW)
        page.click("#pw-form button[type=submit]")
        page.wait_for_selector(".sidebar")

        # 프로젝트 생성
        page.goto(f"{base}/#/projects")
        page.click("#new")
        page.fill("[name=project_key]", "E2E")
        page.fill("[name=name]", "E2E 검증 프로젝트")
        page.select_option("[name=project_type]", "AX")
        page.click(".modal footer .btn.primary")
        page.wait_for_selector("text=개요·설정")

        # 환경
        page.goto(f"{base}/#/project/environments")
        page.click("#add")
        page.fill("[name=name]", "검증계")
        page.select_option("[name=environment_type]", "TEST")
        page.fill("[name=base_url]", "http://test.internal")
        page.click(".modal footer .btn.primary")
        page.wait_for_selector("text=검증계")

        # 도구 연결 + 결과 파일 가져오기(JUnit, Promptfoo)
        for tool, fixture in (("GENERIC_JUNIT", "junit.xml"), ("PROMPTFOO", "promptfoo-results.json")):
            page.goto(f"{base}/#/integrations")
            page.click("#add")
            page.select_option("[name=tool_type]", tool)
            page.click(".modal footer .btn.primary")
            page.wait_for_selector(".modal [name=display_name]")
            if tool == "PROMPTFOO":
                page.fill("[name=cfg_workspace]", "/tmp")
            page.click(".modal footer .btn.primary")
            page.wait_for_selector("[data-import]")
            page.locator("[data-import]").last.click()
            page.set_input_files("[name=files]", str(FIXTURES / fixture))
            page.click(".modal footer .btn.primary")
            page.wait_for_selector("text=실행 정보")
            page.wait_for_selector(".page-head .badge.ok, .page-head .badge.warn", timeout=30000)
        shot("05-job")

        # 결함 등록
        page.goto(f"{base}/#/defects")
        page.click("#add")
        page.fill("[name=title]", "E2E 결함")
        page.select_option("[name=severity]", "HIGH")
        page.click(".modal footer .btn.primary")
        page.wait_for_selector("text=처리 이력")
        shot("06-defect")

        # 보고서 생성
        page.goto(f"{base}/#/reports")
        page.click("#new")
        page.select_option("[name=format]", "PDF")
        page.click(".modal footer .btn.primary")
        page.wait_for_selector("text=다운로드", timeout=30000)
        shot("07-reports")

        routes = ["dashboard", "overview", "project", "project/members", "project/ci", "policy", "requirements", "requirements/trace",
                  "tests", "runs", "ai-datasets", "ai-evaluations", "copilot", "checks/code", "checks/performance",
                  "checks/security", "checks/data", "defects", "integrations", "jobs", "evidence", "audit",
                  "admin/users", "admin/system", "admin/audit", "notifications"]
        for r in routes:
            page.goto(f"{base}/#/{r}")
            page.wait_for_selector("#view .page-head, #view .error-box", timeout=15000)
            if page.locator("#view .error-box").count():
                errors.append(f"route {r}: {page.locator('#view .error-box').inner_text()}")
            if r in ("dashboard", "project/ci", "policy", "integrations", "ai-evaluations", "checks/security", "admin/system"):
                shot(f"route-{r.replace('/', '-')}")
        # 대시보드에서 실제 측정값이 표시되는지 확인
        page.goto(f"{base}/#/dashboard")
        page.wait_for_selector("text=영역별 점수")
        page.wait_for_selector("text=AX 핵심 지표")
        page.wait_for_selector("text=AI 보안 공격 방어율")
        page.wait_for_selector("text=테스트 진척률")
        body = page.inner_text("#view")
        if "기능 테스트 통과율" not in page.content() or "66.7" not in body and "66.67" not in page.content():
            errors.append("dashboard: 기능 테스트 통과율 값이 표시되지 않음")
        browser.close()
    for e in errors:
        print("ERROR", e)
    print("UI smoke:", "FAILED" if errors else "OK")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], Path(sys.argv[3]) if len(sys.argv) > 3 else None))
