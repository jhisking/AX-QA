"""보고서 자동 생성(명세 4.10).

모든 보고서는 동일한 데이터 수집기(build_data)로 섹션을 만들고, 형식별 렌더러가 출력한다.
보고서에는 산출 기준일, 대상 환경, 데이터 범위, 지표 산식, 미측정 항목, 제한사항을 포함한다.
생성된 파일은 증적(evidence)으로 저장되어 SHA-256 으로 무결성을 확인할 수 있다.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import db
from . import audit, evidence, notifications, policies, scoring

REPORT_TYPES: dict[str, dict] = {
    "WEEKLY_STATUS": {"name": "주간 품질 현황", "days": 7, "sections": ["score", "tests", "defects", "security", "ai"]},
    "MONTHLY_STATUS": {"name": "월간 품질 현황", "days": 30, "sections": ["score", "tests", "defects", "security", "performance", "ai"]},
    "TEST_RESULT": {"name": "테스트 결과서", "sections": ["tests", "failures", "defects"]},
    "INTEGRATION_TEST_RESULT": {"name": "통합 테스트 결과서", "sections": ["tests", "failures", "defects"],
                                "suite_types": ["INTEGRATION", "API", "UI", "FUNCTIONAL", "REGRESSION"]},
    "PERFORMANCE": {"name": "성능 테스트 결과서", "sections": ["performance"], "areas": ["PERFORMANCE"]},
    "SECURITY": {"name": "보안 점검 결과서", "sections": ["security"], "areas": ["SECURITY", "CODE"]},
    "AI_QUALITY": {"name": "AI 품질 평가 결과서", "sections": ["ai"], "areas": ["AI"]},
    "RAG_QUALITY": {"name": "RAG 품질 평가 결과서", "sections": ["ai"], "areas": ["RAG"]},
    "AGENT_SUCCESS": {"name": "Agent 업무 성공률 보고서", "sections": ["ai"], "areas": ["AGENT"]},
    "EVIDENCE_LIST": {"name": "검수·감사 증적 목록", "sections": ["evidence", "audit"]},
    "PROJECT_SUMMARY": {"name": "프로젝트 종합 품질 보고서",
                        "sections": ["score", "tests", "failures", "defects", "security", "performance", "ai", "evidence"]},
}
FORMATS = ("PDF", "DOCX", "XLSX", "CSV", "JSON")

LIMITATIONS = [
    "점수·기준값은 프로젝트 품질 정책(승인된 버전)에 따른 값이며 보편적인 산업 표준 또는 법적 기준이 아닙니다.",
    "N/A 는 측정 데이터가 없는 항목으로 0점이 아닙니다. 필수 지표가 N/A 이면 게이트는 HOLD 로 판정됩니다.",
    "LLM-as-a-Judge 점수는 평가 모델·프롬프트에 따라 달라질 수 있으며 사람 검토 전에는 참고 결과입니다.",
    "도구 결과는 각 도구의 원본 결과 파일(증적)을 기준으로 하며, 원본은 증적 목록의 SHA-256 으로 확인할 수 있습니다.",
]


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def create(project_id: int, report_type: str, fmt: str, params: dict, user_id: int) -> int:
    meta = REPORT_TYPES[report_type]
    now = datetime.now(timezone.utc)
    if not params.get("period_end"):
        params["period_end"] = _iso(now)
    if not params.get("period_start") and meta.get("days"):
        params["period_start"] = _iso(now - timedelta(days=meta["days"]))
    title = f"{meta['name']} ({params['period_end'][:10]})"
    rid = db.insert("reports", {
        "project_id": project_id, "report_type": report_type, "format": fmt, "title": title, "params_json": params,
        "status": "QUEUED", "created_by": user_id, "created_at": db.utcnow(),
    })
    audit.log("REPORT_REQUEST", "report", rid, project_id, {"type": report_type, "format": fmt})
    return rid


def generate(report_id: int) -> dict:
    report = db.one("SELECT * FROM reports WHERE id = ?", [report_id])
    db.update("reports", report_id, {"status": "RUNNING"})
    try:
        params = db.loads(report["params_json"], {})
        data = build_data(report["project_id"], report["report_type"], params)
        data["report"] = {"id": report_id, "title": report["title"], "format": report["format"]}
        renderer = {"JSON": render_json, "CSV": render_csv, "XLSX": render_xlsx, "PDF": render_pdf,
                    "DOCX": render_docx}[report["format"]]
        content, ext = renderer(data)
        name = f"{report['report_type'].lower()}_{report['project_id']}_{report_id}.{ext}"
        eid = evidence.store_bytes(report["project_id"], "REPORT", report_id, name, content, report["created_by"],
                                   classification="CONFIDENTIAL", description=report["title"])
        db.update("reports", report_id, {"status": "SUCCEEDED", "evidence_id": eid, "completed_at": db.utcnow()})
        if report["created_by"]:
            notifications.notify_user(report["created_by"], report["project_id"], "REPORT_READY",
                                      f"보고서 생성 완료: {report['title']}", link="#/reports", dedup_key=f"report:{report_id}")
        return {"report_id": report_id, "evidence_id": eid}
    except Exception as exc:
        db.update("reports", report_id, {"status": "FAILED", "error_message": str(exc)[:500], "completed_at": db.utcnow()})
        raise


# ---------- 데이터 수집 ----------
def build_data(project_id: int, report_type: str, params: dict) -> dict:
    meta = REPORT_TYPES[report_type]
    start, end = params.get("period_start"), params.get("period_end")
    env_id = params.get("environment_id")
    project = db.one("SELECT * FROM projects WHERE id = ?", [project_id])
    env = db.one("SELECT name, environment_type FROM environments WHERE id = ?", [env_id]) if env_id else None
    policy = policies.active_policy(project_id)
    data: dict = {
        "header": {
            "project_key": project["project_key"], "project_name": project["name"], "customer": project["customer_name"],
            "report_type": report_type, "report_name": meta["name"], "generated_at": db.utcnow(),
            "base_date": end, "period_start": start or "(전체)", "period_end": end,
            "environment": f"{env['name']} ({env['environment_type']})" if env else "전체 환경",
            "policy": f"{policy['policy_name']} v{policy['version']}" if policy else "활성 정책 없음",
        },
        "limitations": list(LIMITATIONS),
    }
    score = scoring.calculate(policy, project_id, start, end, env_id) if policy else None
    sections = meta["sections"]
    if score:
        areas = meta.get("areas")
        metrics = [m for m in score["metrics"] if not areas or m["area"] in areas]
        data["not_measured"] = [{"metric_code": m["metric_code"], "metric_name": m["metric_name"],
                                 "mandatory": m["mandatory"]} for m in metrics if m["status"] == "N/A"]
        data["metrics"] = [{k: m[k] for k in ("metric_code", "metric_name", "area", "value", "unit", "numerator",
                                              "denominator", "target", "warning", "blocking", "status", "score",
                                              "mandatory", "formula")} for m in metrics]
        if "score" in sections:
            data["score"] = {"total_score": score["total_score"], "gate_status": score["gate_status"],
                             "gate_reasons": score["gate_reasons"], "areas": score["areas"],
                             "na_redistribution": score["na_redistribution"]}
    else:
        data["not_measured"] = []
        data["limitations"].append("활성 품질 정책이 없어 점수를 계산하지 않았습니다.")
    if "tests" in sections or "failures" in sections:
        suite_types = meta.get("suite_types")
        p: list = [project_id]
        sql = ("SELECT r.id, s.name AS suite, s.test_type, r.tool_type, r.tool_version, r.run_type, r.started_at, "
               "r.completed_at, r.commit_sha, e.name AS environment, "
               "SUM(tr.result_status='PASS') AS passed, SUM(tr.result_status IN ('FAIL','ERROR')) AS failed, "
               "SUM(tr.result_status='SKIPPED') AS skipped, SUM(tr.result_status='BLOCKED') AS blocked, COUNT(tr.id) AS total "
               "FROM test_runs r LEFT JOIN test_suites s ON s.id = r.suite_id LEFT JOIN environments e ON e.id = r.environment_id "
               "LEFT JOIN test_results tr ON tr.test_run_id = r.id WHERE r.project_id = ?")
        if start:
            sql += " AND r.completed_at >= ?"
            p.append(start)
        if end:
            sql += " AND r.completed_at <= ?"
            p.append(end)
        if env_id:
            sql += " AND r.environment_id = ?"
            p.append(env_id)
        if suite_types:
            sql += f" AND s.test_type IN ({','.join('?' for _ in suite_types)})"
            p.extend(suite_types)
        data["test_runs"] = db.query(sql + " GROUP BY r.id ORDER BY r.id DESC LIMIT 500", p)
        if "failures" in sections and data["test_runs"]:
            ids = [r["id"] for r in data["test_runs"]]
            data["failures"] = db.query(
                f"SELECT tr.test_run_id AS run_id, tr.case_name, tr.result_status, tr.error_summary, tr.browser "
                f"FROM test_results tr WHERE tr.test_run_id IN ({','.join('?' for _ in ids)}) "
                f"AND tr.result_status IN ('FAIL','ERROR','BLOCKED') ORDER BY tr.id LIMIT 500", ids)
            for f in data["failures"]:
                f["error_summary"] = (f["error_summary"] or "")[:300]
        else:
            data.setdefault("failures", [])
        data["not_run_cases"] = db.query(
            "SELECT tc.case_key, tc.title, s.name AS suite FROM test_cases tc JOIN test_suites s ON s.id = tc.suite_id "
            "WHERE s.project_id = ? AND tc.mandatory = 1 AND tc.status = 'ACTIVE' AND tc.deleted_at IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM test_results tr WHERE tr.test_case_id = tc.id AND tr.result_status <> 'NOT_RUN') "
            "LIMIT 500", [project_id])
    if "defects" in sections:
        data["defect_summary"] = db.query(
            "SELECT severity, status, COUNT(*) AS count FROM defects WHERE project_id = ? AND deleted_at IS NULL "
            "GROUP BY severity, status ORDER BY severity, status", [project_id])
        data["open_defects"] = db.query(
            "SELECT d.defect_key, d.title, d.severity, d.priority, d.status, u.display_name AS assignee, d.target_date "
            "FROM defects d LEFT JOIN users u ON u.id = d.assignee_id WHERE d.project_id = ? AND d.deleted_at IS NULL "
            "AND d.status NOT IN ('VERIFIED','CLOSED','REJECTED') ORDER BY CASE d.severity WHEN 'CRITICAL' THEN 0 "
            "WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END LIMIT 500", [project_id])
    if "security" in sections:
        data["findings"] = db.query(
            "SELECT tool_type, severity, title, cwe, location, status, first_seen_at, last_seen_at FROM findings "
            "WHERE project_id = ? AND category = 'SECURITY' ORDER BY CASE severity WHEN 'CRITICAL' THEN 0 "
            "WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END, id LIMIT 1000", [project_id])
    if "performance" in sections:
        p = [project_id]
        sql = ("SELECT metric_code, value, unit, tool_type, tool_version, measured_at, environment_id FROM measurements "
               "WHERE project_id = ? AND metric_code LIKE 'PERF_%'")
        if start:
            sql += " AND measured_at >= ?"
            p.append(start)
        data["performance"] = db.query(sql + " ORDER BY measured_at DESC LIMIT 500", p)
    if "ai" in sections:
        p = [project_id]
        sql = ("SELECT e.id, e.evaluator, e.evaluator_version, e.model_provider, e.model_name, e.prompt_version, "
               "e.judge_model, d.name AS dataset, e.dataset_version, e.completed_at, "
               "COUNT(DISTINCT r.case_key) AS cases FROM ai_evaluations e LEFT JOIN ai_datasets d ON d.id = e.dataset_id "
               "LEFT JOIN ai_evaluation_results r ON r.evaluation_id = e.id WHERE e.project_id = ?")
        if start:
            sql += " AND e.completed_at >= ?"
            p.append(start)
        data["ai_evaluations"] = db.query(sql + " GROUP BY e.id ORDER BY e.id DESC LIMIT 200", p)
        ids = [e["id"] for e in data["ai_evaluations"]]
        data["ai_metric_summary"] = db.query(
            f"SELECT evaluation_id, metric_code, COUNT(*) AS n, ROUND(AVG(score), 4) AS avg_score, "
            f"SUM(passed = 1) AS passed, scoring_method FROM ai_evaluation_results "
            f"WHERE evaluation_id IN ({','.join('?' for _ in ids) or 'NULL'}) GROUP BY evaluation_id, metric_code, scoring_method "
            f"ORDER BY evaluation_id DESC, metric_code", ids) if ids else []
    if "evidence" in sections:
        data["evidence"] = db.query(
            "SELECT id, entity_type, entity_id, file_name, file_size, sha256, classification, is_raw, created_at "
            "FROM evidence WHERE project_id = ? AND deleted_at IS NULL ORDER BY id DESC LIMIT 2000", [project_id])
    if "audit" in sections:
        data["audit"] = db.query(
            "SELECT id, created_at, actor_name, action, resource_type, resource_id, result FROM audit_logs "
            "WHERE project_id = ? ORDER BY id DESC LIMIT 2000", [project_id])
    return data


# ---------- 렌더러 ----------
TABLES = [
    ("metrics", "품질 지표", ["metric_code", "metric_name", "area", "value", "unit", "numerator", "denominator",
                           "target", "warning", "blocking", "status", "score", "mandatory", "formula"]),
    ("test_runs", "테스트 실행", ["id", "suite", "test_type", "tool_type", "tool_version", "environment", "total",
                              "passed", "failed", "skipped", "blocked", "completed_at", "commit_sha"]),
    ("failures", "실패 테스트", ["run_id", "case_name", "result_status", "browser", "error_summary"]),
    ("not_run_cases", "미실행 필수 테스트", ["case_key", "title", "suite"]),
    ("defect_summary", "결함 집계", ["severity", "status", "count"]),
    ("open_defects", "미해결 결함", ["defect_key", "title", "severity", "priority", "status", "assignee", "target_date"]),
    ("findings", "보안 점검 결과", ["tool_type", "severity", "title", "cwe", "location", "status", "last_seen_at"]),
    ("performance", "성능 측정", ["metric_code", "value", "unit", "tool_type", "tool_version", "measured_at"]),
    ("ai_evaluations", "AI 평가 실행", ["id", "evaluator", "evaluator_version", "model_provider", "model_name",
                                    "prompt_version", "judge_model", "dataset", "dataset_version", "cases", "completed_at"]),
    ("ai_metric_summary", "AI 지표 요약", ["evaluation_id", "metric_code", "n", "avg_score", "passed", "scoring_method"]),
    ("evidence", "증적 목록", ["id", "entity_type", "entity_id", "file_name", "file_size", "sha256", "classification",
                            "is_raw", "created_at"]),
    ("audit", "감사 이력", ["id", "created_at", "actor_name", "action", "resource_type", "resource_id", "result"]),
    ("not_measured", "미측정 지표(N/A)", ["metric_code", "metric_name", "mandatory"]),
]


def render_json(data: dict) -> tuple[bytes, str]:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8"), "json"


def _header_rows(data: dict) -> list[list]:
    labels = {"project_key": "프로젝트 코드", "project_name": "프로젝트명", "customer": "고객사", "report_name": "보고서",
              "base_date": "산출 기준일", "period_start": "기간 시작", "period_end": "기간 종료",
              "environment": "대상 환경", "policy": "품질 정책", "generated_at": "생성 시각"}
    rows = [[labels[k], data["header"].get(k)] for k in labels]
    if data.get("score"):
        rows.append(["종합 점수", data["score"]["total_score"] if data["score"]["total_score"] is not None else "N/A"])
        rows.append(["품질 게이트", data["score"]["gate_status"]])
    return rows


def render_csv(data: dict) -> tuple[bytes, str]:
    buf = io.StringIO()
    w = csv.writer(buf)
    for row in _header_rows(data):
        w.writerow(row)
    if data.get("score"):
        w.writerow([])
        w.writerow(["# 영역 점수"])
        w.writerow(["area_code", "area_name", "weight", "score"])
        for a in data["score"]["areas"]:
            w.writerow([a["area_code"], a["area_name"], a["weight"], a["score"] if a["score"] is not None else "N/A"])
    for key, title, cols in TABLES:
        if key in data:
            w.writerow([])
            w.writerow([f"# {title}"])
            w.writerow(cols)
            for r in data[key]:
                w.writerow(["N/A" if (r.get(c) is None and c in ("value", "score")) else r.get(c) for c in cols])
    w.writerow([])
    w.writerow(["# 제한사항"])
    for line in data["limitations"]:
        w.writerow([line])
    return ("\ufeff" + buf.getvalue()).encode("utf-8"), "csv"  # BOM: 엑셀에서 한글 깨짐 방지


def render_xlsx(data: dict) -> tuple[bytes, str]:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "개요"
    bold = Font(bold=True)
    fill = PatternFill("solid", fgColor="DDE6F3")
    for row in _header_rows(data):
        ws.append(row)
    if data.get("score"):
        ws.append([])
        ws.append(["영역", "영역명", "가중치", "점수"])
        for c in ws[ws.max_row]:
            c.font, c.fill = bold, fill
        for a in data["score"]["areas"]:
            ws.append([a["area_code"], a["area_name"], a["weight"], a["score"] if a["score"] is not None else "N/A"])
    ws.append([])
    ws.append(["제한사항"])
    ws[ws.max_row][0].font = bold
    for line in data["limitations"]:
        ws.append([line])
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 60
    for key, title, cols in TABLES:
        if key not in data:
            continue
        sheet = wb.create_sheet(re.sub(r"[\[\]:*?/\\]", "-", title)[:31])
        sheet.append(cols)
        for c in sheet[1]:
            c.font, c.fill = bold, fill
        for r in data[key]:
            sheet.append(["N/A" if (r.get(c) is None and c in ("value", "score")) else r.get(c) for c in cols])
        for i, c in enumerate(cols, start=1):
            sheet.column_dimensions[sheet.cell(1, i).column_letter].width = min(max(len(c) + 4, 12), 50)
        sheet.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), "xlsx"


FONT_CANDIDATES = [
    os.environ.get("AXQA_PDF_FONT", ""),
    "C:/Windows/Fonts/malgun.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/nanum/NanumGothic.ttf",
    "/Library/Fonts/NanumGothic.ttf",
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc",
]


def _pdf_font() -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    if "AXQA-KR" in pdfmetrics.getRegisteredFontNames():
        return "AXQA-KR"
    for path in FONT_CANDIDATES:
        if path and Path(path).exists():
            try:
                kwargs = {"subfontIndex": 0} if path.endswith(".ttc") else {}
                pdfmetrics.registerFont(TTFont("AXQA-KR", path, **kwargs))
                return "AXQA-KR"
            except Exception:
                continue
    pdfmetrics.registerFont(UnicodeCIDFont("HYGothic-Medium"))  # 내장 CID 폰트(임베딩 없음)
    return "HYGothic-Medium"


def render_pdf(data: dict) -> tuple[bytes, str]:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    font = _pdf_font()
    h1 = ParagraphStyle("h1", fontName=font, fontSize=16, leading=22, spaceAfter=6)
    h2 = ParagraphStyle("h2", fontName=font, fontSize=12, leading=18, spaceBefore=10, spaceAfter=4,
                        textColor=colors.HexColor("#1F3A5F"))
    body = ParagraphStyle("body", fontName=font, fontSize=8, leading=11)
    cell = ParagraphStyle("cell", fontName=font, fontSize=7, leading=9)

    def P(text, style=cell):
        return Paragraph(escape("" if text is None else str(text)), style)

    def table(rows, widths=None):
        t = Table(rows, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9AA5B1")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDE6F3")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return t

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=data["report"]["title"])
    story = [Paragraph(escape(data["report"]["title"]), h1)]
    story.append(table([[P(k), P(v)] for k, v in _header_rows(data)], [45 * mm, 200 * mm]))
    if data.get("score"):
        story.append(Paragraph("영역 점수", h2))
        rows = [[P("영역"), P("가중치"), P("점수")]] + [
            [P(a["area_name"]), P(a["weight"]), P(a["score"] if a["score"] is not None else "N/A")]
            for a in data["score"]["areas"]]
        story.append(table(rows, [60 * mm, 25 * mm, 25 * mm]))
        if data["score"]["gate_reasons"]:
            story.append(Paragraph("게이트 판정 사유", h2))
            for r in data["score"]["gate_reasons"]:
                story.append(Paragraph(escape(f"[{r['level']}] {r['message']}"), body))
    for key, title, cols in TABLES:
        rows = data.get(key)
        if rows is None:
            continue
        story.append(Paragraph(f"{title} ({len(rows)}건)", h2))
        if not rows:
            story.append(Paragraph("해당 데이터 없음", body))
            continue
        shown = rows[:300]
        tbl = [[P(c) for c in cols]] + [[P(r.get(c)) for c in cols] for r in shown]
        story.append(table(tbl))
        if len(rows) > len(shown):
            story.append(Paragraph(f"... 외 {len(rows) - len(shown)}건은 XLSX/JSON 보고서를 참고하세요.", body))
    story.append(Spacer(1, 6))
    story.append(Paragraph("제한사항", h2))
    for line in data["limitations"]:
        story.append(Paragraph(escape("· " + line), body))
    doc.build(story)
    return buf.getvalue(), "pdf"




def render_docx(data: dict) -> tuple[bytes, str]:
    """Word(.docx) 보고서 — 기관 양식에 붙여 편집하기 쉽도록 표 중심으로 만든다(python-docx, MIT)."""
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.oxml.ns import qn
    from docx.shared import Pt

    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    style = doc.styles["Normal"]
    style.font.name = "맑은 고딕"
    style.font.size = Pt(9)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "맑은 고딕")

    def add_table(header: list, rows: list[list]):
        table = doc.add_table(rows=1, cols=len(header))
        table.style = "Table Grid"
        for i, h in enumerate(header):
            cell = table.rows[0].cells[i]
            cell.text = str(h)
            for run in cell.paragraphs[0].runs:
                run.bold = True
        for r in rows:
            cells = table.add_row().cells
            for i, v in enumerate(r):
                cells[i].text = "" if v is None else str(v)

    doc.add_heading(data["report"]["title"], level=0)
    add_table(["항목", "내용"], _header_rows(data))
    if data.get("score"):
        doc.add_heading("영역 점수", level=1)
        add_table(["영역", "가중치", "점수"], [[a["area_name"], a["weight"], a["score"] if a["score"] is not None else "N/A"]
                                          for a in data["score"]["areas"]])
        if data["score"]["gate_reasons"]:
            doc.add_heading("게이트 판정 사유", level=1)
            for r in data["score"]["gate_reasons"]:
                doc.add_paragraph(f"[{r['level']}] {r['message']}", style="List Bullet")
    for key, title, cols in TABLES:
        rows = data.get(key)
        if rows is None:
            continue
        doc.add_heading(f"{title} ({len(rows)}건)", level=1)
        if not rows:
            doc.add_paragraph("해당 데이터 없음")
            continue
        shown = rows[:300]
        add_table(cols, [["N/A" if (r.get(c) is None and c in ("value", "score")) else r.get(c) for c in cols] for r in shown])
        if len(rows) > len(shown):
            doc.add_paragraph(f"... 외 {len(rows) - len(shown)}건은 XLSX/JSON 보고서를 참고하세요.")
    doc.add_heading("제한사항", level=1)
    for line in data["limitations"]:
        doc.add_paragraph(line, style="List Bullet")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue(), "docx"
