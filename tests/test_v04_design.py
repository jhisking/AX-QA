"""v0.4: 화면 설계 → 단위테스트 체크리스트, 업무 흐름 → 통합테스트 체크리스트, 엑셀 산출물, 내장 트레이스(LangSmith 대체)."""
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from openpyxl import load_workbook

from axqa import db

from .conftest import Client, drain, make_user
from .test_flows import metric

SIGNUP_HTML = """<html><head><title>회원 가입</title></head><body><form action="/done" method="get">
<label for="nm">성명</label><input id="nm" name="user_name" required maxlength="20" minlength="2">
<label for="em">이메일</label><input type="email" id="em" name="email" required>
<input type="number" id="age" name="age" min="0" max="120" aria-label="나이">
<select id="dept" name="dept" required aria-label="부서"><option value="">선택</option><option value="QA">품질</option><option value="DEV">개발</option></select>
<label><input type="radio" name="gender" value="M">남</label><label><input type="radio" name="gender" value="F">여</label>
<input type="date" id="sd" name="start_date" aria-label="시작일"><input type="date" id="ed" name="end_date" aria-label="종료일">
<input type="file" id="att" name="att" accept=".pdf,.hwp">
<textarea id="memo" name="memo" maxlength="500" placeholder="메모"></textarea>
<button type="submit" id="btnSave">저장</button><button type="button" id="btnCancel">취소</button>
</form><table id="list"><tr><th>번호</th><th>성명</th></tr></table></body></html>"""

FLOW = {
    "lanes": [{"id": "A", "name": "신청자"}, {"id": "B", "name": "팀장"}, {"id": "C", "name": "시스템"}],
    "nodes": [
        {"id": "s", "type": "START", "label": "출장 신청 시작", "lane": "A", "x": 40, "y": 40},
        {"id": "t1", "type": "SCREEN", "label": "출장 신청서 작성", "lane": "A", "x": 200, "y": 40},
        {"id": "d1", "type": "DECISION", "label": "팀장 검토", "lane": "B", "x": 360, "y": 190},
        {"id": "t2", "type": "TASK", "label": "보완 요청", "lane": "B", "x": 360, "y": 300},
        {"id": "x1", "type": "SYSTEM", "label": "ERP 예산 확인", "lane": "C", "x": 520, "y": 340},
        {"id": "d2", "type": "DECISION", "label": "예산 충분", "lane": "C", "x": 680, "y": 340},
        {"id": "e1", "type": "END", "label": "승인 완료", "lane": "B", "x": 840, "y": 190},
        {"id": "e2", "type": "END", "label": "반려", "lane": "B", "x": 840, "y": 290},
    ],
    "edges": [
        {"id": "a", "from": "s", "to": "t1"}, {"id": "b", "from": "t1", "to": "d1"},
        {"id": "c", "from": "d1", "to": "x1", "label": "승인"}, {"id": "d", "from": "d1", "to": "t2", "label": "보완"},
        {"id": "e", "from": "t2", "to": "t1"}, {"id": "f", "from": "d1", "to": "e2", "label": "반려"},
        {"id": "g", "from": "x1", "to": "d2"}, {"id": "h", "from": "d2", "to": "e1", "label": "예"},
        {"id": "i", "from": "d2", "to": "e2", "label": "아니오", "exception": True},
    ],
}


def _screen(admin, pid, **extra):
    scan = admin.post(f"/api/v1/projects/{pid}/ui-screens/scan", {"html": SIGNUP_HTML})
    assert scan.status_code == 200, scan.json
    r = admin.post(f"/api/v1/projects/{pid}/ui-screens", {"name": "회원 가입", "url": "/join", "importance": 5, "change_frequency": 4,
                                                          "elements": scan.json["elements"], **extra})
    assert r.status_code == 201, r.json
    return r.json


def _xlsx(resp):
    assert resp.status_code == 200, resp.json if resp.is_json else resp.status_code
    return load_workbook(io.BytesIO(resp.data))


# ---------- 화면 설계 → 단위테스트 체크리스트 ----------
def test_screen_scan_and_unit_checklist(app, admin, project):
    pid = project["id"]
    scr = _screen(admin, pid)
    assert scr["screen_code"] == "SCR-001" and scr["version"] == 1 and scr["risk_score"] == 20
    els = {e["element_key"]: e for e in scr["elements"]}
    assert els["user_name"]["required"] == 1 and els["user_name"]["max_length"] == 20 and els["user_name"]["selector"] == "#nm"
    assert els["dept"]["options"] == ["품질", "개발"] and els["gender"]["options"] == ["남", "여"]
    assert els["btnsave"]["action"] == "SAVE" and els["list"]["element_type"] == "GRID"
    c = admin.post(f"/api/v1/ui-screens/{scr['id']}/checklists").json
    assert c["kind"] == "UNIT" and c["version"] == 1 and c["source"]["code"] == "SCR-001"
    items = c["items"]
    assert items[0]["item_code"] == "UT-SCR-001-001"
    checks = [(i["category"], i["check_item"], i["test_data"]) for i in items]
    assert ("길이(경계값)", "최대 길이 초과(21자) 입력", "21자 문자열 (예: 가가가가가가가가가가가가…)") in checks
    assert any(cat == "형식(동등분할)" and "이메일 무효" in chk for cat, chk, _ in checks)
    assert any(cat == "값 범위(경계값)" and data == "121" for cat, _, data in checks)
    assert any(cat == "항목 간 검증" and "시작일이 종료일보다" in chk for cat, chk, _ in checks)
    assert any(cat == "보안 입력" and data == "<script>alert(1)</script>" for cat, _, data in checks)
    assert any(cat == "버튼 동작" and "중복" in chk for cat, chk, _ in checks)
    assert all(i["priority"] in ("HIGH", "MEDIUM", "LOW") for i in items)
    # 결과 입력 + 수동 항목 → 화면 수정 → 재생성 시 결과·수동 항목 이어받기
    first = next(i for i in items if i["check_item"] == "최대 길이 초과(21자) 입력")
    r = admin.patch(f"/api/v1/checklist-items/{first['id']}", {"result": "FAIL", "note": "21자 저장됨"})
    assert r.status_code == 200 and r.json["tester"] and r.json["tested_at"]
    man = admin.post(f"/api/v1/checklists/{c['id']}/items", {"check_item": "개인정보 수집 동의 확인", "category": "추가 항목"}).json
    assert man["origin"] == "MANUAL" and man["item_code"].startswith("UT-SCR-001-M")
    new_els = [dict(e) for e in scr["elements"] if e["element_key"] != "memo"]
    assert admin.put(f"/api/v1/ui-screens/{scr['id']}/elements", {"elements": new_els}).json["version"] == 2
    assert admin.get(f"/api/v1/checklists/{c['id']}").json["source"]["outdated"] is True
    c2 = admin.post(f"/api/v1/ui-screens/{scr['id']}/checklists").json
    assert c2["version"] == 2 and c2["source_version"] == 2 and c2["is_latest"]
    carried = next(i for i in c2["items"] if i["check_item"] == "최대 길이 초과(21자) 입력")
    assert carried["result"] == "FAIL" and carried["note"] == "21자 저장됨"
    assert any(i["check_item"] == "개인정보 수집 동의 확인" and i["origin"] == "MANUAL" for i in c2["items"])
    assert not any("메모" in (i["target"] or "") for i in c2["items"])
    assert len(admin.get(f"/api/v1/projects/{pid}/checklists").json) == 1  # 최신만
    assert len(admin.get(f"/api/v1/projects/{pid}/checklists?all=1").json) == 2
    # 입력 검증
    bad = admin.put(f"/api/v1/ui-screens/{scr['id']}/elements", {"elements": [
        {"element_key": "a", "label": "A", "element_type": "TEXT", "min_length": 5, "max_length": 2},
        {"element_key": "a", "label": "B", "element_type": "NOPE"}]})
    assert bad.status_code == 400 and len(bad.json["details"]) >= 3
    empty = admin.post(f"/api/v1/projects/{pid}/ui-screens", {"name": "빈 화면"}).json
    assert admin.post(f"/api/v1/ui-screens/{empty['id']}/checklists").json["code"] == "NO_ELEMENTS"
    assert admin.post(f"/api/v1/projects/{pid}/ui-screens", {"screen_code": "SCR-001", "name": "중복"}).status_code == 409


def test_checklist_results_metrics_and_excel_roundtrip(app, admin, project):
    pid = project["id"]
    scr = _screen(admin, pid)
    c = admin.post(f"/api/v1/ui-screens/{scr['id']}/checklists").json
    ids = [i["id"] for i in c["items"]]
    assert admin.post(f"/api/v1/checklists/{c['id']}/bulk-result", {"result": "PASS", "item_ids": ids[:10]}).json["updated"] == 10
    admin.patch(f"/api/v1/checklist-items/{ids[10]}", {"result": "FAIL"})
    admin.patch(f"/api/v1/checklist-items/{ids[11]}", {"result": "NA"})
    st = admin.get(f"/api/v1/checklists/{c['id']}").json["stats"]
    assert (st["PASS"], st["FAIL"], st["NA"]) == (10, 1, 1) and st["pass_rate"] == round(10 * 100 / 11, 1)
    # 품질 지표 반영
    rows = db.query("SELECT * FROM measurements WHERE project_id = ? AND metric_code = 'UNIT_CHECKLIST_PASS_RATE' ORDER BY id DESC", [pid])
    assert rows and (rows[0]["numerator"], rows[0]["denominator"]) == (10, 11)
    ex = db.query("SELECT * FROM measurements WHERE project_id = ? AND metric_code = 'CHECKLIST_EXEC_RATE' ORDER BY id DESC", [pid])[0]
    assert (ex["numerator"], ex["denominator"]) == (11, len(ids) - 1)
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    m = metric(d, "UNIT_CHECKLIST_PASS_RATE")
    assert m is None or round(m["value"], 2) == round(10 * 100 / 11, 2)  # AX 정책은 전체 지표 포함
    # 엑셀 산출물: 표지·요약·개정이력·체크리스트, 결과 목록 검증, 요약 수식
    wb = _xlsx(admin.get(f"/api/v1/checklists/{c['id']}/export"))
    assert wb.sheetnames[:4] == ["표지", "요약", "개정이력", "체크리스트"]
    ws = wb["체크리스트"]
    head = [cell.value for cell in ws[4]]
    assert head[:5] == ["No", "항목ID", "분류", "대상", "확인 내용"] and "테스트 절차" not in head and "결과" in head
    assert ws.cell(row=5, column=2).value == "UT-SCR-001-001"
    assert any('"미수행,통과,실패,차단,해당없음"' in (dv.formula1 or "") for dv in ws.data_validations.dataValidation)
    assert str(wb["요약"]["D2"].value).startswith("=COUNTIF('체크리스트'!")
    assert wb["표지"]["B5"].value == "단위테스트 체크리스트"
    # 엑셀에서 결과를 적어 다시 올리기
    rcol = head.index("결과") + 1
    ncol = head.index("비고") + 1
    ws.cell(row=5 + 12, column=rcol, value="실패")
    ws.cell(row=5 + 12, column=ncol, value="엑셀 입력")
    ws.cell(row=5 + 13, column=rcol, value="통과")
    ws.cell(row=5 + 14, column=rcol, value="이상한값")
    buf = io.BytesIO()
    wb.save(buf)
    r = admin.post(f"/api/v1/checklists/{c['id']}/import", data={"file": (io.BytesIO(buf.getvalue()), "result.xlsx")})
    assert r.status_code == 200, r.json
    assert r.json["updated"] == 2 and len(r.json["invalid_results"]) == 1
    item13 = admin.get(f"/api/v1/checklists/{c['id']}").json["items"][12]
    assert item13["result"] == "FAIL" and item13["note"] == "엑셀 입력"
    bad = admin.post(f"/api/v1/checklists/{c['id']}/import", data={"file": (io.BytesIO(b"not excel"), "x.xlsx")})
    assert bad.status_code == 400 and bad.json["code"] == "INVALID_FILE"
    # 전체 묶음 출력
    wb2 = _xlsx(admin.get(f"/api/v1/projects/{pid}/checklists/export?kind=UNIT"))
    assert "SCR-001" in wb2.sheetnames and "요약" in wb2.sheetnames
    # 테스트 케이스로 등록(두 번 해도 중복 없음)
    t1 = admin.post(f"/api/v1/checklists/{c['id']}/to-test-cases").json
    t2 = admin.post(f"/api/v1/checklists/{c['id']}/to-test-cases").json
    assert t1["created"] == len(ids) and t2["created"] == 0 and t2["updated"] == len(ids)
    cases = admin.get(f"/api/v1/test-suites/{t1['suite_id']}/cases").json
    assert cases[0]["case_key"] == "UT-SCR-001-001"


def test_screen_definition_excel_roundtrip(app, admin, project):
    pid = project["id"]
    scr = _screen(admin, pid)
    wb = _xlsx(admin.get(f"/api/v1/projects/{pid}/ui-screens/export"))
    assert {"표지", "개정이력", "화면 목록", "화면 항목 정의"} <= set(wb.sheetnames)
    assert wb["화면 목록"]["A2"].value == "SCR-001" and wb["화면 목록"]["I2"].value == 20
    # 다른 프로젝트로 가져오기 → 같은 항목
    other = admin.post("/api/v1/projects", {"project_key": "PRJ2", "name": "다른", "project_type": "SI"}).json
    wb["화면 항목 정의"].append(["SCR-002", 1, "x", "목록에 없음", "텍스트"])
    buf = io.BytesIO()
    wb.save(buf)
    r = admin.post(f"/api/v1/projects/{other['id']}/ui-screens/import", data={"file": (io.BytesIO(buf.getvalue()), "def.xlsx")}).json
    assert r["created"] == 1 and any("SCR-002" in w for w in r["warnings"])
    imported = admin.get(f"/api/v1/projects/{other['id']}/ui-screens").json[0]
    got = admin.get(f"/api/v1/ui-screens/{imported['id']}").json["elements"]
    want = scr["elements"]
    keys = ("element_key", "label", "element_type", "required", "max_length", "min_value", "max_value", "options", "action", "selector")
    assert [{k: e[k] for k in keys} for e in got] == [{k: e[k] for k in keys} for e in want]
    # 다시 가져오면 갱신(중복 생성 안 함)
    r = admin.post(f"/api/v1/projects/{other['id']}/ui-screens/import", data={"file": (io.BytesIO(buf.getvalue()), "def.xlsx")}).json
    assert (r["created"], r["updated"]) == (0, 1)


# ---------- 업무 흐름 → 통합테스트 체크리스트 ----------
def test_business_flow_integration_checklist(app, admin, project):
    pid = project["id"]
    scr = _screen(admin, pid)
    flow = json.loads(json.dumps(FLOW))
    flow["nodes"][1]["screen_id"] = scr["id"]
    f = admin.post(f"/api/v1/projects/{pid}/business-flows", {"name": "출장 신청·승인", "diagram": flow}).json
    assert f["flow_code"] == "BF-001" and not [i for i in f["issues"] if i["level"] == "ERROR"]
    v = admin.post(f"/api/v1/business-flows/{f['id']}/validate").json
    assert v["path_count"] == 6 and v["paths"][0] == "출장 신청서 작성 → 팀장 검토(승인) → ERP 예산 확인 → 예산 충분(예) → 승인 완료"
    c = admin.post(f"/api/v1/business-flows/{f['id']}/checklists").json
    assert c["kind"] == "INTEGRATION" and c["items"][0]["item_code"] == "IT-BF-001-001"
    cats = [i["category"] for i in c["items"]]
    assert cats[0] == "시나리오(정상 흐름)" and cats.count("시나리오(예외 흐름)") == 4
    main = c["items"][0]
    assert main["steps"].splitlines() == ["1. [신청자] (화면) 출장 신청서 작성", "2. [팀장] (판단) 팀장 검토: 승인",
                                          "3. [시스템] (연계) ERP 예산 확인", "4. [시스템] (판단) 예산 충분: 예", "→ 종료: 승인 완료"]
    assert sum(1 for i in c["items"] if i["category"] == "시스템 연계") == 3
    assert any(i["category"] == "화면 연계" and i["target"] == "SCR-001 회원 가입" for i in c["items"])
    assert any(i["category"] == "업무 이관" and i["target"] == "신청자 → 팀장" for i in c["items"])
    assert sum(1 for i in c["items"] if i["category"] == "분기 조건") == 7  # 조건 5 + 판단별 경계값 2
    # 엑셀: 통합은 사전조건·절차 열 포함, 업무흐름 정의서
    wb = _xlsx(admin.get(f"/api/v1/checklists/{c['id']}/export"))
    head = [x.value for x in wb["체크리스트"][4]]
    assert "테스트 절차" in head and "사전 조건" in head
    assert wb["표지"]["B5"].value == "통합테스트 체크리스트(시나리오)"
    wf = _xlsx(admin.get(f"/api/v1/projects/{pid}/business-flows/export"))
    assert wf["업무흐름 목록"]["A2"].value == "BF-001" and wf["단계 정의"].max_row == 9 and wf["연결 정의"].max_row == 10
    # 흐름 수정 → 오류가 있으면 생성 거부
    broken = json.loads(json.dumps(FLOW))
    broken["edges"] = [e for e in broken["edges"] if e["id"] != "h"]
    r = admin.put(f"/api/v1/business-flows/{f['id']}", {"diagram": broken}).json
    assert r["version"] == 2 and any(i["level"] == "ERROR" for i in r["issues"])
    bad = admin.post(f"/api/v1/business-flows/{f['id']}/checklists")
    assert bad.status_code == 400 and bad.json["code"] == "FLOW_INVALID" and bad.json["details"]
    # 새 흐름 기본 템플릿(시작·종료·레인)
    blank = admin.post(f"/api/v1/projects/{pid}/business-flows", {"name": "빈 흐름"}).json
    assert blank["flow_code"] == "BF-002" and len(blank["diagram"]["lanes"]) == 3
    lst = admin.get(f"/api/v1/projects/{pid}/business-flows").json
    assert lst[0]["checklist"]["total"] == len(c["items"]) and lst[1]["errors"] >= 1


def test_design_permissions_and_isolation(app, admin, project):
    pid = project["id"]
    scr = _screen(admin, pid)
    c = admin.post(f"/api/v1/ui-screens/{scr['id']}/checklists").json
    item = c["items"][0]
    viewer = make_user(admin, app, "designviewer", [], pid, "VIEWER")
    dev = make_user(admin, app, "designdev", [], pid, "DEVELOPER")
    assert viewer.get(f"/api/v1/ui-screens/{scr['id']}").status_code == 200
    assert viewer.post(f"/api/v1/projects/{pid}/ui-screens", {"name": "x"}).status_code == 403
    assert viewer.patch(f"/api/v1/checklist-items/{item['id']}", {"result": "PASS"}).status_code == 403
    assert viewer.get(f"/api/v1/checklists/{c['id']}/export").status_code == 200
    assert dev.patch(f"/api/v1/checklist-items/{item['id']}", {"result": "PASS"}).status_code == 200
    assert dev.patch(f"/api/v1/checklist-items/{item['id']}", {"check_item": "바꿈"}).status_code == 403
    assert dev.post(f"/api/v1/ui-screens/{scr['id']}/checklists").status_code == 403
    assert admin.delete(f"/api/v1/checklist-items/{item['id']}").json["code"] == "GENERATED_ITEM"
    other = admin.post("/api/v1/projects", {"project_key": "ISO2", "name": "격리", "project_type": "SI"}).json
    outsider = make_user(admin, app, "outsider", [], other["id"], "QA_ENGINEER")
    assert outsider.get(f"/api/v1/ui-screens/{scr['id']}").status_code == 404
    assert outsider.get(f"/api/v1/checklists/{c['id']}").status_code == 404
    assert outsider.patch(f"/api/v1/checklist-items/{item['id']}", {"result": "FAIL"}).status_code == 404
    assert outsider.get(f"/api/v1/projects/{pid}/checklists/export?kind=UNIT").status_code == 404
    acts = {r["action"] for r in db.query("SELECT action FROM audit_logs WHERE project_id = ?", [pid])}
    assert {"UI_SCREEN_CREATE", "CHECKLIST_GENERATE", "CHECKLIST_ITEM_UPDATE", "DELIVERABLE_EXPORT"} <= acts


# ---------- 화면 모델 → Playwright 초안 → AX-QA 러너로 실제 실행 ----------
class _Signup(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = (SIGNUP_HTML if not self.path.startswith("/done") else "<html><title>완료</title><body>저장되었습니다</body></html>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))


def test_playwright_draft_runs_with_real_browser(app, admin, project, tmp_path):
    from .test_runner_playwright import _global_playwright
    pw = _global_playwright()
    if not pw:
        pytest.skip("전역 Playwright 미설치")
    pid = project["id"]
    scr = _screen(admin, pid)
    server = HTTPServer(("127.0.0.1", 0), _Signup)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        r = admin.get(f"/api/v1/ui-screens/{scr['id']}/playwright?base_url=http://127.0.0.1:{server.server_port}")
        assert r.status_code == 200 and "SCR-001.spec.ts" in r.headers["Content-Disposition"]
        spec = r.data.decode()
        assert "test('화면 진입'" in spec and '"필수 누락: 성명"' in spec and '"최대 길이 초과: 성명"' in spec
        ws = tmp_path / "pw"
        (ws / "tests").mkdir(parents=True)
        (ws / "node_modules" / ".bin").mkdir(parents=True)
        (ws / "node_modules" / "playwright").symlink_to(pw)
        shim = ws / "node_modules" / "@playwright" / "test"  # @playwright/test → playwright/test (같은 테스트 러너)
        shim.mkdir(parents=True)
        (shim / "package.json").write_text('{"name": "@playwright/test", "main": "index.js"}')
        (shim / "index.js").write_text("module.exports = require('playwright/test');\n")
        (ws / "node_modules" / ".bin" / "playwright").symlink_to(pw / "cli.js")
        (ws / "playwright.config.js").write_text("module.exports = { testDir: './tests', timeout: 20000, use: { headless: true } };\n")
        (ws / "tests" / "SCR-001.spec.ts").write_text(spec, encoding="utf-8")
        integ = admin.post(f"/api/v1/projects/{pid}/integrations", {"tool_type": "PLAYWRIGHT",
                                                                    "config": {"workspace": str(ws), "executable": "playwright"}}).json
        job = admin.post(f"/api/v1/integrations/{integ['id']}/run", {"timeout_sec": 300}).json
        drain(app)
        job = admin.get(f"/api/v1/jobs/{job['id']}").json
        assert job["status"] == "SUCCEEDED", (job, admin.get(f"/api/v1/jobs/{job['id']}/log").json)
        run = admin.get(f"/api/v1/test-runs/{job['result']['test_run_id']}").json
        # 화면 진입·정상 저장·필수 누락 3건(성명·이메일·부서)·최대 길이(성명) 모두 실제 브라우저에서 통과
        log = admin.get(f"/api/v1/jobs/{job['id']}/log").json
        assert run["counts"] == {"PASS": 6}, (run["counts"], str(log)[-3000:])
    finally:
        server.shutdown()


# ---------- 내장 트레이스(LangSmith 대체) ----------
def _runs(trace="t1", error=False, t0="2026-12-04T00:00:00Z"):
    return [
        {"id": f"{trace}-root", "trace_id": trace, "name": "rag-pipeline", "run_type": "chain", "start_time": t0,
         "end_time": "2026-12-04T00:00:02Z", "inputs": {"question": "홍길동(hong@corp.kr) 연차는?"}, "outputs": {"output": "15일"}},
        {"id": f"{trace}-ret", "trace_id": trace, "parent_run_id": f"{trace}-root", "name": "search", "run_type": "retriever",
         "start_time": t0, "end_time": "2026-12-04T00:00:00.300Z", "outputs": {"docs": ["취업규칙 3조"]}},
        {"id": f"{trace}-llm", "trace_id": trace, "parent_run_id": f"{trace}-root", "name": "answer", "run_type": "llm",
         "start_time": "2026-12-04T00:00:00.300Z", "end_time": "2026-12-04T00:00:02Z", "model": "exaone",
         "usage": {"prompt_tokens": 100, "completion_tokens": 20}, "cost": 0.002,
         **({"error": "TimeoutError: 30s"} if error else {"outputs": {"output": "15일"}})},
    ]


def test_builtin_traces_api(app, admin, project):
    pid = project["id"]
    r = admin.post(f"/api/v1/projects/{pid}/traces", {"runs": _runs("t1") + _runs("t2", error=True)})
    assert r.status_code == 202 and r.json["created"] == 6
    lst = admin.get(f"/api/v1/projects/{pid}/traces").json
    assert {x["trace_id"]: x["status"] for x in lst} == {"t1": "SUCCESS", "t2": "ERROR"}
    t1 = next(x for x in lst if x["trace_id"] == "t1")
    assert t1["run_count"] == 3 and t1["tokens"] == 120 and t1["latency_ms"] == 2000
    det = admin.get(f"/api/v1/projects/{pid}/traces/t1").json
    assert [(x["name"], x["depth"]) for x in det["runs"]] == [("rag-pipeline", 0), ("search", 1), ("answer", 1)]
    assert "[이메일]" in det["root"]["inputs_json"] and "hong@corp.kr" not in det["root"]["inputs_json"]  # 기본 마스킹
    # 같은 run 재전송 → 갱신(중복 없음)
    again = admin.post(f"/api/v1/projects/{pid}/traces", {"runs": _runs("t1")}).json
    assert (again["created"], again["updated"]) == (0, 3)
    assert admin.post(f"/api/v1/projects/{pid}/traces", {"runs": [{"id": "x"}]}).json["errors"]
    # 피드백·데이터셋
    fb = admin.post(f"/api/v1/projects/{pid}/traces/t1/feedback", {"key": "correctness", "score": 1, "comment": "정확"})
    assert fb.status_code == 201
    assert admin.post(f"/api/v1/projects/{pid}/traces/t1/feedback", {"key": "x", "score": 3}).status_code == 400
    assert admin.get(f"/api/v1/projects/{pid}/traces").json[-1]["feedback_count"] in (0, 1)
    ds = admin.post(f"/api/v1/projects/{pid}/ai-datasets", {"name": "운영 질문", "category": "RAG"}).json
    add = admin.post(f"/api/v1/projects/{pid}/traces/t1/to-dataset", {"dataset_id": ds["id"]})
    assert add.status_code == 201 and add.json["case_key"] == "trace-t1"
    assert admin.post(f"/api/v1/projects/{pid}/traces/t1/to-dataset", {"dataset_id": ds["id"]}).json["code"] == "DUPLICATE"
    case = db.one("SELECT * FROM ai_dataset_cases WHERE id = ?", [add.json["case_id"]])
    assert json.loads(case["input_json"])["question"].startswith("홍길동([이메일])") and "15일" in case["expected_output"]
    assert "취업규칙" in case["reference_context"]
    # 기간 요약 → 품질 지표
    db.execute("UPDATE trace_runs SET start_time = ? WHERE project_id = ?", [db.utcnow(), pid])
    s = admin.post(f"/api/v1/projects/{pid}/traces/summarize", {"hours": 1}).json
    ms = {m["metric_code"]: m for m in s["measurements"]}
    assert (ms["AI_ERROR_RATE"]["numerator"], ms["AI_ERROR_RATE"]["denominator"]) == (1, 6)
    assert ms["AI_TOKENS_PER_QUERY"]["value"] == 120 and ms["AI_COST_PER_QUERY"]["value"] == 0.002
    # 마스킹 해제는 승인 권한 필요, 보존기간 정리
    ai = make_user(admin, app, "traceai", [], pid, "AI_ENGINEER")
    assert ai.put(f"/api/v1/projects/{pid}", {"settings": {"trace_masking": False}}).status_code == 403
    admin.put(f"/api/v1/projects/{pid}", {"settings": {"trace_retention_days": 1}})
    db.execute("UPDATE trace_runs SET start_time = '2000-01-01T00:00:00Z' WHERE trace_id = 't2'")
    from axqa.services import traces
    assert traces.purge_expired() == 3
    assert admin.get(f"/api/v1/projects/{pid}/traces/t2").status_code == 404


def test_trace_sdk_with_project_token(app, admin, project):
    """tools/axqa_trace.py SDK → 실제 HTTP 서버 → 프로젝트 API 토큰으로 수집, 중첩 run·예외 기록."""
    import importlib.util
    from pathlib import Path

    from werkzeug.serving import make_server
    pid = project["id"]
    token = admin.post(f"/api/v1/projects/{pid}/api-tokens", {"name": "rag-app", "expires_days": 30}).json["token"]
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        spec = importlib.util.spec_from_file_location("axqa_trace", Path(__file__).resolve().parents[1] / "tools" / "axqa_trace.py")
        sdk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sdk)
        tracer = sdk.Tracer(f"http://127.0.0.1:{srv.server_port}", token=token, project_id=pid, session_id="s-1", flush_interval=0.2)

        @tracer.traceable(run_type="retriever")
        def search(q):
            return ["doc-1", "doc-2"]

        @tracer.traceable(run_type="llm", name="answer")
        def answer(q, docs):
            tracer.set_usage(prompt_tokens=50, completion_tokens=10, model="exaone", cost=0.001)
            if "실패" in q:
                raise TimeoutError("LLM 지연")
            return f"{q} → {len(docs)}건 근거"

        @tracer.traceable(name="pipeline")
        def pipeline(q):
            return answer(q, search(q))

        assert pipeline("연차") == "연차 → 2건 근거"
        with pytest.raises(TimeoutError):
            pipeline("실패 질문")
        tracer.close()
        assert tracer.sent == 6 and tracer.dropped == 0
        lst = admin.get(f"/api/v1/projects/{pid}/traces").json
        assert len(lst) == 2 and {x["status"] for x in lst} == {"SUCCESS", "ERROR"}
        det = admin.get(f"/api/v1/projects/{pid}/traces/{lst[0]['trace_id']}").json
        assert [r["name"] for r in det["runs"]] == ["pipeline", "search", "answer"] and det["runs"][2]["model"] == "exaone"
        assert det["runs"][0]["session_id"] == "s-1"
        # 토큰은 다른 API(설계 등)에 쓸 수 없다
        c = Client(app)
        assert c.c.get(f"/api/v1/ui-screens/1", headers={"Authorization": f"Bearer {token}"}).status_code == 403
        # 서버가 없어도 애플리케이션은 멈추지 않음
        dead = sdk.Tracer("http://127.0.0.1:9", token=token, project_id=pid, flush_interval=0.1, timeout=0.5)

        @dead.traceable()
        def f():
            return 1
        assert f() == 1
        dead.close()
        assert dead.dropped == 1
    finally:
        srv.shutdown()
