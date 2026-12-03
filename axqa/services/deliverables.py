"""엑셀 산출물: 화면정의서 · 업무흐름 정의서 · 단위/통합 테스트 체크리스트(표지·개정이력·요약 포함) 출력과 가져오기.

공공·SI 산출물 관행에 맞춰 표지(문서명·사업명·문서번호·버전·작성/검토/승인), 개정이력, 본문, 요약 시트를 만든다.
요약 시트의 집계는 엑셀 수식(COUNTIF)이라 담당자가 엑셀에서 결과를 채우면 바로 갱신된다.
엑셀에 결과를 적어 다시 올리면(import_checklist_results) 항목 ID 로 맞춰 결과·수행자·비고를 반영한다.
"""
from __future__ import annotations

import io
import json
import re
from datetime import datetime

from .. import db
from . import audit, design
from .checklist_rules import ACTIONS, ELEMENT_TYPES, FORMATS, SCREEN_TYPES, risk_score
from .flow_rules import NODE_TYPES

PRIORITY_LABELS = {"HIGH": "상", "MEDIUM": "중", "LOW": "하"}
RESULT_FROM_LABEL = {v: k for k, v in design.RESULT_LABELS.items()} | {k: k for k in design.RESULTS} | {
    "P": "PASS", "F": "FAIL", "O": "PASS", "X": "FAIL", "N/A": "NA", "": "NOT_RUN", "-": "NOT_RUN"}
HEADER_FILL = "1F4E79"
SUB_FILL = "DDEBF7"


def _styles():
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    thin = Side(style="thin", color="808080")
    return {
        "title": Font(name="맑은 고딕", size=18, bold=True),
        "h": Font(name="맑은 고딕", size=10, bold=True, color="FFFFFF"),
        "b": Font(name="맑은 고딕", size=10, bold=True),
        "n": Font(name="맑은 고딕", size=10),
        "hfill": PatternFill("solid", fgColor=HEADER_FILL),
        "sfill": PatternFill("solid", fgColor=SUB_FILL),
        "border": Border(left=thin, right=thin, top=thin, bottom=thin),
        "wrap": Alignment(wrap_text=True, vertical="top"),
        "center": Alignment(horizontal="center", vertical="center", wrap_text=True),
    }


def _safe_title(text: str) -> str:
    return re.sub(r"[\\/*?:\[\]]", "_", text)[:31] or "Sheet"


def _table(ws, start_row: int, headers: list[tuple[str, int]], rows: list[list], st: dict) -> int:
    """헤더(이름, 너비) + 행. 테두리·줄바꿈·필터·틀 고정. 마지막 행 번호 반환."""
    from openpyxl.utils import get_column_letter
    for col, (name, width) in enumerate(headers, 1):
        c = ws.cell(row=start_row, column=col, value=name)
        c.font, c.fill, c.border, c.alignment = st["h"], st["hfill"], st["border"], st["center"]
        ws.column_dimensions[get_column_letter(col)].width = width
    r = start_row
    for r, values in enumerate(rows, start_row + 1):
        for col, v in enumerate(values, 1):
            c = ws.cell(row=r, column=col, value=v)
            c.font, c.border, c.alignment = st["n"], st["border"], st["wrap"]
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    last = max(r, start_row)
    ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(headers))}{last}"
    ws.print_title_rows = f"{start_row}:{start_row}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return last


def _cover(wb, st: dict, doc_name: str, project: dict, doc_no: str, version: str, author: str, extra: list[tuple[str, str]]):
    ws = wb.active
    ws.title = "표지"
    ws.column_dimensions["A"].width = 4
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 48
    ws.merge_cells("B3:C3")
    ws["B3"] = project["name"]
    ws["B3"].font = st["b"]
    ws.merge_cells("B5:C6")
    ws["B5"] = doc_name
    ws["B5"].font, ws["B5"].alignment = st["title"], st["center"]
    rows = [("사업명", project["name"]), ("프로젝트 키", project["project_key"]), ("문서번호", doc_no), ("버전", version),
            ("작성일", datetime.now().strftime("%Y-%m-%d")), ("작성자", author), ("검토자", ""), ("승인자", ""), *extra]
    for i, (k, v) in enumerate(rows, 9):
        a, b = ws.cell(row=i, column=2, value=k), ws.cell(row=i, column=3, value=v)
        a.font, a.fill, a.border, a.alignment = st["b"], st["sfill"], st["border"], st["center"]
        b.font, b.border, b.alignment = st["n"], st["border"], st["wrap"]
    ws.cell(row=len(rows) + 11, column=2, value="AX-QA Platform 에서 자동 생성한 문서입니다. 검토자·승인자 서명 후 산출물로 사용하세요.").font = st["n"]
    ws.sheet_view.showGridLines = False
    return ws


def _history(wb, st: dict, rows: list[list]):
    ws = wb.create_sheet("개정이력")
    _table(ws, 1, [("버전", 10), ("변경일", 14), ("작성자", 14), ("변경 내용", 70)], rows, st)
    return ws


def _save(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _user_name(user_id) -> str:
    if not user_id:
        return ""
    u = db.one("SELECT display_name, username FROM users WHERE id = ?", [user_id])
    return (u["display_name"] or u["username"]) if u else ""


# ---------- 체크리스트 ----------
def _checklist_rows(items: list[dict], unit: bool) -> tuple[list[tuple[str, int]], list[list]]:
    headers = [("No", 6), ("항목ID", 18), ("분류", 14), ("대상", 20), ("확인 내용", 40)]
    if not unit:
        headers += [("사전 조건", 24), ("테스트 절차", 44)]
    headers += [("테스트 데이터", 28), ("기대 결과", 40), ("우선순위", 9), ("결과", 10), ("수행자", 10), ("수행일", 12),
                ("결함ID", 12), ("비고", 24)]
    rows = []
    for it in items:
        row = [it["seq"], it["item_code"], it["category"], it.get("target"), it["check_item"]]
        if not unit:
            row += [it.get("precondition"), it.get("steps")]
        row += [it.get("test_data"), it.get("expected_result"), PRIORITY_LABELS.get(it["priority"], it["priority"]),
                design.RESULT_LABELS.get(it["result"], it["result"]), it.get("tester"), (it.get("tested_at") or "")[:10],
                it.get("defect_key"), it.get("note")]
        rows.append(row)
    return headers, rows


def _checklist_sheet(wb, st, title: str, checklist: dict, items: list[dict], source_label: str):
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    unit = checklist["kind"] == "UNIT"
    ws = wb.create_sheet(_safe_title(title))
    ws["A1"] = checklist["title"]
    ws["A1"].font = st["b"]
    ws["A2"] = f"{source_label} · 체크리스트 v{checklist['version']} · 원본 모델 v{checklist['source_version']} · 생성기 {checklist['generator_version']}"
    ws["A2"].font = st["n"]
    headers, rows = _checklist_rows(items, unit)
    last = _table(ws, 4, headers, rows, st)
    names = [h for h, _ in headers]
    rcol = get_column_letter(names.index("결과") + 1)
    pcol = get_column_letter(names.index("우선순위") + 1)
    dv = DataValidation(type="list", formula1='"미수행,통과,실패,차단,해당없음"', allow_blank=True)
    dv.add(f"{rcol}5:{rcol}{max(last, 5) + 200}")
    ws.add_data_validation(dv)
    dvp = DataValidation(type="list", formula1='"상,중,하"', allow_blank=True)
    dvp.add(f"{pcol}5:{pcol}{max(last, 5) + 200}")
    ws.add_data_validation(dvp)
    return ws, rcol, last


def _summary(wb, st, sheets: list[tuple[str, str, int, list[dict], str]]):
    """sheets: (시트이름, 결과열, 마지막행, items, 제목). 결과 집계는 COUNTIF 수식."""
    ws = wb.create_sheet("요약", 1)
    labels = [design.RESULT_LABELS[r] for r in design.RESULTS]
    headers = [("체크리스트", 44), ("전체", 8)] + [(x, 9) for x in labels] + [("수행률(%)", 11), ("통과율(%)", 11)]
    rows = []
    for name, col, last, items, title in sheets:
        ref = f"'{name}'!{col}5:{col}{max(last, 5)}"
        row = [title, len(items)] + [f'=COUNTIF({ref},"{x}")' for x in labels]
        rows.append(row)
    _table(ws, 1, headers, rows, st)
    for r in range(2, len(rows) + 2):
        # 열: A 제목, B 전체, C 미수행, D 통과, E 실패, F 차단, G 해당없음, H 수행률, I 통과율
        ws.cell(row=r, column=8, value=f"=IF(B{r}-G{r}=0,\"-\",ROUND((D{r}+E{r}+F{r})/(B{r}-G{r})*100,1))")
        ws.cell(row=r, column=9, value=f"=IF(D{r}+E{r}+F{r}=0,\"-\",ROUND(D{r}/(D{r}+E{r}+F{r})*100,1))")
        for c in (8, 9):
            ws.cell(row=r, column=c).border = st["border"]
    # 분류별 건수(첫 체크리스트가 하나일 때 유용)
    if len(sheets) == 1:
        name, _, last, items, _ = sheets[0]
        cats = []
        for it in items:
            if it["category"] not in cats:
                cats.append(it["category"])
        start = len(rows) + 4
        ws.cell(row=start - 1, column=1, value="분류별 항목 수").font = st["b"]
        _table(ws, start, [("분류", 44), ("항목 수", 8)],
               [[c, f"=COUNTIF('{name}'!C5:C{max(last, 5)},\"{c}\")"] for c in cats], st)
        ws.freeze_panes = "A2"
    return ws


def checklist_xlsx(checklist: dict) -> tuple[bytes, str]:
    from openpyxl import Workbook
    st = _styles()
    project = db.one("SELECT * FROM projects WHERE id = ?", [checklist["project_id"]])
    items = design.checklist_items(checklist["id"])
    unit = checklist["kind"] == "UNIT"
    if checklist["source_type"] == "SCREEN":
        src = db.one("SELECT screen_code AS code, name FROM ui_screens WHERE id = ?", [checklist["source_id"]])
    else:
        src = db.one("SELECT flow_code AS code, name FROM business_flows WHERE id = ?", [checklist["source_id"]])
    doc_name = "단위테스트 체크리스트" if unit else "통합테스트 체크리스트(시나리오)"
    wb = Workbook()
    s = design.stats(items)
    _cover(wb, st, doc_name, project, f"{project['project_key']}-{'UT' if unit else 'IT'}-{src['code']}", f"v{checklist['version']}.0",
           _user_name(checklist["created_by"]),
           [("대상", f"{src['code']} {src['name']}"), ("항목 수", f"{s['total']}건 (미수행 {s['NOT_RUN']}건)"),
            ("생성 기준", f"{'화면' if unit else '업무흐름'} 모델 v{checklist['source_version']}, 규칙 {checklist['generator_version']}")])
    hist = db.query("SELECT version, created_at, created_by, source_version FROM test_checklists WHERE source_type = ? AND source_id = ? "
                    "AND deleted_at IS NULL ORDER BY version", [checklist["source_type"], checklist["source_id"]])
    _history(wb, st, [[f"v{h['version']}.0", h["created_at"][:10], _user_name(h["created_by"]),
                       f"{'화면' if unit else '업무흐름'} 모델 v{h['source_version']} 기준 자동 생성"] for h in hist])
    name = "체크리스트"
    _, col, last = _checklist_sheet(wb, st, name, checklist, items, f"{src['code']} {src['name']}")
    _summary(wb, st, [(name, col, last, items, checklist["title"])])
    notes = json.loads(checklist.get("notes_json") or "[]")
    if notes:
        wn = wb.create_sheet("생성 참고")
        _table(wn, 1, [("No", 6), ("내용", 100)], [[i, n] for i, n in enumerate(notes, 1)], st)
    fname = f"{project['project_key']}_{'단위' if unit else '통합'}테스트체크리스트_{src['code']}_v{checklist['version']}.xlsx"
    return _save(wb), fname


def checklists_bundle_xlsx(project_id: int, kind: str) -> tuple[bytes, str]:
    """프로젝트 전체(최신 버전) 단위 또는 통합 체크리스트를 한 파일로. 체크리스트마다 시트 1개."""
    from openpyxl import Workbook
    st = _styles()
    project = db.one("SELECT * FROM projects WHERE id = ?", [project_id])
    lists = [c for c in design.latest_checklists(project_id) if c["kind"] == kind]
    unit = kind == "UNIT"
    wb = Workbook()
    total = 0
    sheets = []
    for c in lists:
        items = design.checklist_items(c["id"])
        total += len(items)
        if c["source_type"] == "SCREEN":
            src = db.one("SELECT screen_code AS code, name FROM ui_screens WHERE id = ?", [c["source_id"]])
        else:
            src = db.one("SELECT flow_code AS code, name FROM business_flows WHERE id = ?", [c["source_id"]])
        _, col, last = _checklist_sheet(wb, st, src["code"], c, items, f"{src['code']} {src['name']}")
        sheets.append((_safe_title(src["code"]), col, last, items, c["title"]))
    doc = "단위테스트 체크리스트" if unit else "통합테스트 체크리스트(시나리오)"
    _cover(wb, st, doc, project, f"{project['project_key']}-{'UT' if unit else 'IT'}-ALL", "v1.0", "",
           [("대상", f"{len(lists)}개 {'화면' if unit else '업무흐름'}"), ("항목 수", f"{total}건")])
    _history(wb, st, [["v1.0", datetime.now().strftime("%Y-%m-%d"), "", "프로젝트 최신 체크리스트 통합 출력"]])
    _summary(wb, st, sheets)
    return _save(wb), f"{project['project_key']}_{'단위' if unit else '통합'}테스트체크리스트_전체.xlsx"


def import_checklist_results(checklist: dict, data: bytes, user: dict) -> dict:
    """엑셀(이 시스템이 출력한 양식)에서 항목ID·결과·수행자·수행일·비고를 읽어 반영."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception as exc:  # 잘못된 파일
        raise design.DesignError("INVALID_FILE", f"엑셀 파일을 읽을 수 없습니다: {exc.__class__.__name__}") from None
    items = {it["item_code"]: it for it in design.checklist_items(checklist["id"])}
    updated, unknown, invalid, unchanged = 0, [], [], 0
    for ws in wb.worksheets:
        header_row, cols = None, {}
        for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=10, values_only=True), 1):
            names = [str(v).strip() if v is not None else "" for v in row]
            if "항목ID" in names and "결과" in names:
                header_row, cols = r_idx, {n: i for i, n in enumerate(names) if n}
                break
        if not header_row:
            continue
        for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
            code = row[cols["항목ID"]] if cols["항목ID"] < len(row) else None
            if not code:
                continue
            code = str(code).strip()
            it = items.get(code)
            if not it:
                unknown.append(code)
                continue
            raw = row[cols["결과"]] if cols["결과"] < len(row) else None
            result = RESULT_FROM_LABEL.get(str(raw).strip().upper() if raw is not None else "", None)
            if result is None:
                result = RESULT_FROM_LABEL.get(str(raw).strip(), None)
            if result is None:
                invalid.append(f"{code}: '{raw}'")
                continue

            def cell(name):
                i = cols.get(name)
                v = row[i] if i is not None and i < len(row) else None
                return str(v).strip() if v not in (None, "") else None
            values = {"result": result, "note": cell("비고")}
            if cell("수행자"):
                values["tester"] = cell("수행자")
            tested = row[cols["수행일"]] if "수행일" in cols and cols["수행일"] < len(row) else None
            if isinstance(tested, datetime):
                values["tested_at"] = tested.strftime("%Y-%m-%dT00:00:00Z")
            elif tested and re.match(r"^\d{4}-\d{2}-\d{2}", str(tested)):
                values["tested_at"] = str(tested)[:10] + "T00:00:00Z"
            if result == it["result"] and values.get("note") == it.get("note") and values.get("tester", it.get("tester")) == it.get("tester"):
                unchanged += 1
                continue
            if result == "NOT_RUN":
                values.update({"tester": None, "tested_at": None})
            elif "tested_at" not in values and result != it["result"]:
                values["tested_at"] = db.utcnow()
            if result != "NOT_RUN" and not values.get("tester") and not it.get("tester"):
                values["tester"] = user.get("display_name") or user.get("username")
            values["updated_at"] = db.utcnow()
            db.update("test_checklist_items", it["id"], values)
            updated += 1
        break
    else:
        raise design.DesignError("NO_CHECKLIST_SHEET", "'항목ID'·'결과' 열이 있는 시트를 찾지 못했습니다.")
    audit.log("CHECKLIST_IMPORT_RESULTS", "test_checklist", checklist["id"], checklist["project_id"],
              {"updated": updated, "unknown": len(unknown), "invalid": len(invalid)})
    design.record_metrics(checklist["project_id"])
    return {"updated": updated, "unchanged": unchanged, "unknown_items": unknown[:50], "invalid_results": invalid[:50]}


# ---------- 화면정의서 ----------
SCREEN_HEADERS = [("화면ID", 12), ("화면명", 24), ("유형", 10), ("메뉴 경로", 24), ("URL", 24), ("요구사항ID", 12), ("업무 중요도(1-5)", 10),
                  ("변경 빈도(1-5)", 10), ("위험도", 8), ("항목 수", 8), ("모델 버전", 8), ("설명", 40)]
ELEMENT_HEADERS = [("화면ID", 12), ("No", 6), ("항목ID", 18), ("항목명", 20), ("유형", 12), ("필수", 6), ("읽기전용", 8), ("최소길이", 8),
                   ("최대길이", 8), ("최솟값", 8), ("최댓값", 8), ("형식", 12), ("정규식", 16), ("선택값/컬럼/확장자", 30), ("기본값", 12),
                   ("버튼 동작", 12), ("위치(CSS)", 20), ("설명", 30)]
TYPE_FROM_LABEL = {v: k for k, v in ELEMENT_TYPES.items()} | {k: k for k in ELEMENT_TYPES}
FORMAT_FROM_LABEL = {v: k for k, v in FORMATS.items()} | {k: k for k in FORMATS}
ACTION_FROM_LABEL = {v: k for k, v in ACTIONS.items()} | {k: k for k in ACTIONS}
SCREEN_TYPE_FROM_LABEL = {v: k for k, v in SCREEN_TYPES.items()} | {k: k for k in SCREEN_TYPES}


def screens_xlsx(project_id: int) -> tuple[bytes, str]:
    from openpyxl import Workbook
    st = _styles()
    project = db.one("SELECT * FROM projects WHERE id = ?", [project_id])
    screens = db.query("SELECT s.*, r.requirement_key FROM ui_screens s LEFT JOIN requirements r ON r.id = s.requirement_id "
                       "WHERE s.project_id = ? AND s.deleted_at IS NULL ORDER BY s.screen_code", [project_id])
    wb = Workbook()
    _cover(wb, st, "화면 정의서", project, f"{project['project_key']}-UI-DEF", "v1.0", "", [("화면 수", f"{len(screens)}개")])
    _history(wb, st, [["v1.0", datetime.now().strftime("%Y-%m-%d"), "", "AX-QA 화면 설계에서 출력"]])
    ws = wb.create_sheet("화면 목록")
    rows, erows = [], []
    for s in screens:
        els = design.elements(s["id"])
        rows.append([s["screen_code"], s["name"], SCREEN_TYPES.get(s["screen_type"], s["screen_type"]), s.get("menu_path"), s.get("url"),
                     s.get("requirement_key"), s["importance"], s["change_frequency"], risk_score(s["importance"], s["change_frequency"]),
                     len(els), s["version"], s.get("description")])
        for i, e in enumerate(els, 1):
            erows.append([s["screen_code"], i, e["element_key"], e["label"], ELEMENT_TYPES.get(e["element_type"], e["element_type"]),
                          "Y" if e["required"] else "", "Y" if e["readonly"] else "", e.get("min_length"), e.get("max_length"),
                          e.get("min_value"), e.get("max_value"), FORMATS.get(e.get("format") or "", e.get("format")), e.get("pattern"),
                          ", ".join(e["options"]), e.get("default_value"), ACTIONS.get(e.get("action") or "", e.get("action")),
                          e.get("selector"), e.get("description")])
    _table(ws, 1, SCREEN_HEADERS, rows, st)
    _table(wb.create_sheet("화면 항목 정의"), 1, ELEMENT_HEADERS, erows, st)
    return _save(wb), f"{project['project_key']}_화면정의서.xlsx"


def import_screens(project_id: int, data: bytes, user_id: int) -> dict:
    """화면정의서 엑셀(이 시스템 양식: '화면 목록'·'화면 항목 정의' 시트) → 화면 생성/갱신. 같은 화면ID 는 항목을 교체한다."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception as exc:
        raise design.DesignError("INVALID_FILE", f"엑셀 파일을 읽을 수 없습니다: {exc.__class__.__name__}") from None
    if "화면 목록" not in wb.sheetnames or "화면 항목 정의" not in wb.sheetnames:
        raise design.DesignError("INVALID_TEMPLATE", "'화면 목록'·'화면 항목 정의' 시트가 필요합니다(화면정의서 다운로드 양식 사용).")

    def rows_of(name):
        it = wb[name].iter_rows(values_only=True)
        head = [str(h).strip() if h is not None else "" for h in next(it, [])]
        for r in it:
            if any(v not in (None, "") for v in r):
                yield {head[i]: r[i] for i in range(min(len(head), len(r)))}

    def num(v, cast=float):
        try:
            return cast(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    errors: list[str] = []
    screens: dict[str, dict] = {}
    for r in rows_of("화면 목록"):
        code = str(r.get("화면ID") or "").strip()
        if not code or not r.get("화면명"):
            errors.append(f"화면 목록: 화면ID·화면명 누락 행 건너뜀 ({code or '-'})")
            continue
        screens[code] = {"code": code, "name": str(r["화면명"]).strip()[:200],
                         "screen_type": SCREEN_TYPE_FROM_LABEL.get(str(r.get("유형") or "").strip(), "FORM"),
                         "menu_path": r.get("메뉴 경로"), "url": r.get("URL"), "description": r.get("설명"),
                         "importance": min(5, max(1, num(r.get("업무 중요도(1-5)"), int) or 3)),
                         "change_frequency": min(5, max(1, num(r.get("변경 빈도(1-5)"), int) or 3)),
                         "requirement_key": r.get("요구사항ID"), "elements": []}
    for r in rows_of("화면 항목 정의"):
        code = str(r.get("화면ID") or "").strip()
        if code not in screens:
            errors.append(f"화면 항목 정의: 목록에 없는 화면ID '{code}' 건너뜀")
            continue
        etype = TYPE_FROM_LABEL.get(str(r.get("유형") or "").strip())
        if not etype or not r.get("항목명"):
            errors.append(f"{code}: 항목명·유형 확인 필요 ({r.get('항목ID')}, {r.get('유형')})")
            continue
        opts = [x.strip() for x in str(r.get("선택값/컬럼/확장자") or "").split(",") if x.strip()]
        screens[code]["elements"].append({
            "element_key": str(r.get("항목ID") or f"item_{len(screens[code]['elements']) + 1}").strip()[:60],
            "label": str(r["항목명"]).strip()[:100], "element_type": etype,
            "required": str(r.get("필수") or "").strip().upper() in ("Y", "O", "1", "필수", "TRUE"),
            "readonly": str(r.get("읽기전용") or "").strip().upper() in ("Y", "O", "1", "TRUE"),
            "min_length": num(r.get("최소길이"), int), "max_length": num(r.get("최대길이"), int),
            "min_value": num(r.get("최솟값")), "max_value": num(r.get("최댓값")),
            "format": FORMAT_FROM_LABEL.get(str(r.get("형식") or "").strip()) or None, "pattern": r.get("정규식"),
            "options": opts, "default_value": None if r.get("기본값") in (None, "") else str(r.get("기본값")),
            "action": ACTION_FROM_LABEL.get(str(r.get("버튼 동작") or "").strip()) if etype == "BUTTON" else None,
            "selector": r.get("위치(CSS)"), "description": r.get("설명")})
    created = updated = 0
    now = db.utcnow()
    for s in screens.values():
        req = db.one("SELECT id FROM requirements WHERE project_id = ? AND requirement_key = ? AND deleted_at IS NULL",
                     [project_id, str(s["requirement_key"])]) if s["requirement_key"] else None
        values = {"name": s["name"], "screen_type": s["screen_type"], "menu_path": s["menu_path"], "url": s["url"],
                  "description": s["description"], "importance": s["importance"], "change_frequency": s["change_frequency"],
                  "requirement_id": req["id"] if req else None, "updated_at": now}
        row = db.one("SELECT * FROM ui_screens WHERE project_id = ? AND screen_code = ? AND deleted_at IS NULL", [project_id, s["code"]])
        if row:
            db.update("ui_screens", row["id"], values)
            updated += 1
        else:
            sid = db.insert("ui_screens", {**values, "project_id": project_id, "screen_code": s["code"], "created_by": user_id,
                                           "created_at": now})
            row = db.one("SELECT * FROM ui_screens WHERE id = ?", [sid])
            created += 1
        design.replace_elements(db.one("SELECT * FROM ui_screens WHERE id = ?", [row["id"]]), s["elements"], user_id)
    audit.log("UI_SCREENS_IMPORT", "project", project_id, project_id, {"created": created, "updated": updated, "warnings": len(errors)})
    return {"created": created, "updated": updated, "warnings": errors[:100]}


# ---------- 업무흐름 정의서 ----------
def flows_xlsx(project_id: int) -> tuple[bytes, str]:
    from openpyxl import Workbook
    st = _styles()
    project = db.one("SELECT * FROM projects WHERE id = ?", [project_id])
    flows = db.query("SELECT f.*, r.requirement_key FROM business_flows f LEFT JOIN requirements r ON r.id = f.requirement_id "
                     "WHERE f.project_id = ? AND f.deleted_at IS NULL ORDER BY f.flow_code", [project_id])
    screens = {s["id"]: s for s in db.query("SELECT id, screen_code, name FROM ui_screens WHERE project_id = ?", [project_id])}
    wb = Workbook()
    _cover(wb, st, "업무흐름 정의서", project, f"{project['project_key']}-BF-DEF", "v1.0", "", [("업무흐름 수", f"{len(flows)}개")])
    _history(wb, st, [["v1.0", datetime.now().strftime("%Y-%m-%d"), "", "AX-QA 업무 흐름에서 출력"]])
    frows, nrows, erows = [], [], []
    for f in flows:
        det = design.flow_detail(f)
        d = det["diagram"]
        lanes = {ln["id"]: ln["name"] for ln in d["lanes"]}
        labels = {n["id"]: n["label"] for n in d["nodes"]}
        frows.append([f["flow_code"], f["name"], f.get("requirement_key"), f["importance"], f["change_frequency"], det["risk_score"],
                      len(d["nodes"]), len(d["edges"]), f["version"], "; ".join(i["message"] for i in det["issues"]) or "이상 없음",
                      f.get("description")])
        for i, n in enumerate(sorted(d["nodes"], key=lambda n: (n["x"], n["y"])), 1):
            scr = screens.get(n.get("screen_id"))
            nrows.append([f["flow_code"], i, n["id"], NODE_TYPES[n["type"]], n["label"], lanes.get(n["lane"], ""),
                          f"{scr['screen_code']} {scr['name']}" if scr else "", n.get("description")])
        for e in d["edges"]:
            erows.append([f["flow_code"], labels.get(e["from"]), labels.get(e["to"]), e["label"], "Y" if e["exception"] else ""])
    _table(wb.create_sheet("업무흐름 목록"), 1, [("흐름ID", 10), ("업무흐름명", 26), ("요구사항ID", 12), ("업무 중요도", 10), ("변경 빈도", 10),
                                              ("위험도", 8), ("단계 수", 8), ("연결 수", 8), ("모델 버전", 8), ("검증 결과", 40), ("설명", 40)], frows, st)
    _table(wb.create_sheet("단계 정의"), 1, [("흐름ID", 10), ("No", 6), ("단계ID", 10), ("유형", 12), ("단계명", 28), ("담당", 14),
                                          ("연결 화면", 24), ("설명", 40)], nrows, st)
    _table(wb.create_sheet("연결 정의"), 1, [("흐름ID", 10), ("출발 단계", 28), ("도착 단계", 28), ("조건", 16), ("예외 흐름", 10)], erows, st)
    return _save(wb), f"{project['project_key']}_업무흐름정의서.xlsx"
