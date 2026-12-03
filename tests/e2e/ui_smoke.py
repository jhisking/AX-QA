"""브라우저 E2E 스모크 테스트: 실제 서버에 접속해 주요 화면을 순회하고 콘솔 오류가 없는지 확인한다.

사용법:  python tests/e2e/ui_smoke.py http://127.0.0.1:8080 <초기 관리자 비밀번호> [스크린샷 폴더]
(Python playwright 와 Chromium 필요. CI 에서 실행된다.)
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from axqa.security import totp  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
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
        page.select_option("[name=template_code]", "AX_RAG")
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

        routes = ["dashboard", "overview", "project", "project/members", "project/ci", "quality-plans", "policy", "requirements", "requirements/trace",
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
        # 대시보드 상세 필터·신뢰구간
        page.select_option("#f-type", "FUNCTIONAL")
        page.click("#f-apply")
        page.wait_for_selector("#f-clear")
        page.wait_for_selector("text=95% 신뢰구간", state="attached")
        page.click("#f-clear")
        page.wait_for_selector("#f-apply")

        # 품질 계획서 등록·승인(문서 파일 첨부)
        page.goto(f"{base}/#/quality-plans")
        page.click("#add")
        page.fill("[name=change_reason]", "최초 작성")
        page.set_input_files("[name=file]", str(FIXTURES / "junit.xml"))
        page.click(".modal footer .btn.primary")
        page.wait_for_selector("[data-approve]")
        page.click("[data-approve]")
        page.wait_for_selector("text=현재 승인본: v1")
        shot("08-quality-plans")

        # 프로젝트 외부 알림·법적 보존
        page.goto(f"{base}/#/project")
        page.click("#hook")
        page.fill("[name=webhook_url]", "http://chat.internal/hooks/e2e")
        page.check("[name=ev_DEFECT_CRITICAL]")
        page.check("[name=legal_hold]")
        page.click(".modal footer .btn.primary")
        page.wait_for_selector("text=http://chat.internal/hooks/e2e")
        page.wait_for_selector("text=보존 기간이 지나도")

        # 시스템 관리: 보안 정책 저장, 유지보수 실행, 카드 표시
        page.goto(f"{base}/#/admin/system")
        for t in ("보안 정책", "메일(SMTP)", "디렉터리(LDAP/AD) 로그인", "LLM 사용량(월별)", "메일·Webhook 발송 이력"):
            page.wait_for_selector(f"text={t}")
        page.click("#sec")
        page.fill("[name=rate_limit_per_min]", "1200")
        page.click(".modal footer .btn.primary")
        page.wait_for_selector("text=1200")
        page.click("#maint")
        page.wait_for_selector("text=법적 보존으로 제외")
        shot("09-admin-system")

        # 초대(메일 서버 미설정 → 링크 직접 전달)
        page.goto(f"{base}/#/admin/users")
        page.click("#add")
        page.fill("[name=username]", "e2e-invitee")
        page.fill("[name=display_name]", "초대 사용자")
        page.fill("[name=email]", "invitee@test.internal")
        page.check("[name=invite]")
        page.click(".modal footer .btn.primary")
        page.wait_for_selector(".modal h3:text-is(\"초대 링크\")")
        link = re.search(r"/#/invite/[A-Za-z0-9_-]+", page.inner_text(".modal")).group(0)
        page.click(".modal footer .btn.primary")
        link = base + link
        ctx2 = browser.new_context(locale="ko-KR")
        p2 = ctx2.new_page()
        p2.on("console", lambda m: errors.append(f"invitee console.{m.type}: {m.text}") if m.type == "error" else None)
        p2.goto(link)
        p2.fill("#inv1", "Invitee!Pass2026")
        p2.fill("#inv2", "Invitee!Pass2026")
        p2.click("#inv-form button[type=submit]")
        p2.wait_for_selector(".sidebar")
        ctx2.close()

        # 2단계 인증 설정 → 로그아웃 → OTP 로그인
        page.goto(f"{base}/#/overview")
        page.click("#user-menu")
        page.click("text=2단계 인증 설정")
        page.wait_for_selector("#mfa-secret")
        secret = page.inner_text("#mfa-secret").replace(" ", "")
        page.fill("[name=code]", totp.now_code(secret))
        page.click(".modal footer .btn.primary")
        page.wait_for_selector("text=2단계 인증이 설정되었습니다")
        page.click("#user-menu")
        page.click(".modal footer >> text=로그아웃")
        page.wait_for_selector("#login-form")
        page.fill("#username", "admin")
        page.fill("#password", NEW_PW)
        page.click("#login-form button[type=submit]")
        page.wait_for_selector("#mfa-form")
        shot("10-mfa")
        page.fill("#otp", totp.now_code(secret, time.time() + 30))
        page.click("#mfa-form button[type=submit]")
        page.wait_for_selector(".sidebar")
        browser.close()
    for e in errors:
        print("ERROR", e)
    print("UI smoke:", "FAILED" if errors else "OK")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], Path(sys.argv[3]) if len(sys.argv) > 3 else None))
