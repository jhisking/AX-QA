"""코드에서 API 명세(OpenAPI)와 데이터 사전을 생성한다 — 문서와 구현이 어긋나지 않도록.

    python tools/gen_docs.py        → docs/api/openapi.yaml, docs/database/data-dictionary.md 갱신
"""
from __future__ import annotations

import inspect
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows 콘솔(cp1252 등)에서도 한글 출력
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axqa import __version__  # noqa: E402
from axqa.app import create_app  # noqa: E402
from axqa.config import load_settings  # noqa: E402

TAGS = {"auth": "인증·알림", "admin": "시스템 관리", "projects": "프로젝트", "integrations": "도구 연계·작업",
        "quality": "품질 정책·대시보드·보고서", "tests": "요구사항·테스트", "defects": "결함", "evidence": "증적·감사",
        "ai": "AI 평가·Copilot"}


def openapi() -> str:
    tmp = tempfile.mkdtemp()
    import os
    os.environ.setdefault("AXQA_ADMIN_PASSWORD", "Gen!Docs2026x")
    app = create_app(load_settings(tmp), start_worker=False)
    lines = ["openapi: 3.0.3", "info:", "  title: AX-QA Platform API", f"  version: {__version__}",
             "  description: |", "    코드(Flask 라우트)에서 자동 생성된 API 목록입니다(tools/gen_docs.py).",
             "    인증: 세션 쿠키(axqa_session). 변경 요청(POST/PUT/PATCH/DELETE)은 X-CSRF-Token 헤더 필요.",
             "    오류 형식: {code, message, correlationId, details[]}. 모든 응답에 X-Correlation-ID 헤더.",
             "servers:", "  - url: /api/v1", "paths:"]
    routes: dict[str, list] = {}
    for rule in sorted(app.url_map.iter_rules(), key=lambda r: r.rule):
        if not rule.rule.startswith("/api/v1"):
            continue
        path = re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", rule.rule[len("/api/v1"):])
        view = app.view_functions[rule.endpoint]
        doc = (inspect.getdoc(view) or rule.endpoint.split(".")[-1]).splitlines()[0]
        tag = TAGS.get(rule.endpoint.split(".")[0], "기타")
        params = re.findall(r"{(\w+)}", path)
        for method in sorted(m for m in rule.methods if m not in ("HEAD", "OPTIONS")):
            routes.setdefault(path, []).append((method.lower(), doc, tag, params))
    for path, ops in routes.items():
        lines.append(f"  {path}:")
        for method, doc, tag, params in ops:
            lines += [f"    {method}:", f"      tags: [\"{tag}\"]", f"      summary: \"{doc.replace(chr(34), chr(39))}\""]
            if params:
                lines.append("      parameters:")
                for p in params:
                    lines += [f"        - name: {p}", "          in: path", "          required: true", "          schema: {type: integer}"]
            lines += ["      responses:", "        '200': {description: 성공}", "        '400': {description: 입력 오류}",
                      "        '401': {description: 로그인 필요}", "        '403': {description: 권한 없음/CSRF}",
                      "        '404': {description: 없음 또는 접근 불가(프로젝트 격리)}"]
    return "\n".join(lines) + "\n"


def data_dictionary() -> str:
    sql = (ROOT / "axqa" / "migrations" / "0001_init.sql").read_text(encoding="utf-8")
    con = sqlite3.connect(":memory:")
    con.executescript(sql)
    out = ["# 데이터 사전", "", "`axqa/migrations/*.sql` 에서 자동 생성(tools/gen_docs.py). 주석은 마이그레이션 SQL 을 참고하세요.", ""]
    comments = {}
    table = None
    for line in sql.splitlines():
        m = re.match(r"CREATE TABLE (\w+)", line)
        if m:
            table = m.group(1)
        m = re.match(r"\s+(\w+)\s+[A-Z]+.*?--\s*(.+)$", line)
        if m and table:
            comments[(table, m.group(1))] = m.group(2).strip()
    for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        out += [f"## {name}", "", "| 컬럼 | 타입 | NULL | 기본값 | PK | 설명 |", "|---|---|---|---|---|---|"]
        for cid, col, typ, notnull, default, pk in con.execute(f"PRAGMA table_info({name})"):
            out.append(f"| {col} | {typ} | {'N' if notnull else 'Y'} | {default or ''} | {'Y' if pk else ''} | {comments.get((name, col), '')} |")
        fks = list(con.execute(f"PRAGMA foreign_key_list({name})"))
        if fks:
            out.append("")
            out.append("외래키: " + ", ".join(f"{f[3]} → {f[2]}.{f[4]}" for f in fks))
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    (ROOT / "docs" / "api" / "openapi.yaml").write_text(openapi(), encoding="utf-8")
    (ROOT / "docs" / "database" / "data-dictionary.md").write_text(data_dictionary(), encoding="utf-8")
    print("generated docs/api/openapi.yaml, docs/database/data-dictionary.md")
