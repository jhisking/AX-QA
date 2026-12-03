"""SQLite 접근 계층.

- 요청마다(또는 워커 스레드마다) 연결을 하나 연다.
- 마이그레이션은 axqa/migrations/NNNN_*.sql 파일을 번호 순으로 한 번씩 적용한다.
- SQL은 이 모듈의 헬퍼(query/one/execute/insert)를 통해서만 실행해 파라미터 바인딩을 강제한다.

DB 교체(PostgreSQL 등)가 필요해지면 이 모듈과 마이그레이션 SQL만 바꾸면 되도록
서비스 계층은 표준 SQL과 헬퍼만 사용한다(docs/decisions/ADR-0002 참고).
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

_local = threading.local()
_db_path: Path | None = None


def utcnow() -> str:
    """ISO 8601 UTC 문자열(초 단위). 모든 시각 컬럼은 이 형식으로 저장한다."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def configure(db_path: Path) -> None:
    global _db_path
    _db_path = db_path
    close()


def _open(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def conn() -> sqlite3.Connection:
    """현재 스레드의 연결을 돌려준다(없으면 연다)."""
    c = getattr(_local, "conn", None)
    if c is None:
        if _db_path is None:
            raise RuntimeError("DB가 설정되지 않았습니다. db.configure()를 먼저 호출하세요.")
        c = _open(_db_path)
        _local.conn = c
        _local.depth = 0
    return c


def close() -> None:
    c = getattr(_local, "conn", None)
    if c is not None:
        c.close()
        _local.conn = None


def _row(r: sqlite3.Row | None) -> dict | None:
    return dict(r) if r is not None else None


def query(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    return [dict(r) for r in conn().execute(sql, tuple(params)).fetchall()]


def one(sql: str, params: Iterable[Any] = ()) -> dict | None:
    return _row(conn().execute(sql, tuple(params)).fetchone())


def scalar(sql: str, params: Iterable[Any] = ()) -> Any:
    r = conn().execute(sql, tuple(params)).fetchone()
    return r[0] if r is not None else None


def execute(sql: str, params: Iterable[Any] = ()) -> int:
    """UPDATE/DELETE 실행 후 영향받은 행 수를 돌려준다."""
    return conn().execute(sql, tuple(params)).rowcount


def insert(table: str, values: dict[str, Any]) -> int:
    """dict를 INSERT하고 새 id를 돌려준다. 테이블·컬럼 이름은 코드 상수만 사용한다."""
    cols = list(values.keys())
    for name in [table, *cols]:
        if not name.replace("_", "").isalnum():
            raise ValueError(f"잘못된 식별자: {name}")
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
    return conn().execute(sql, tuple(_adapt(values[c]) for c in cols)).lastrowid


def update(table: str, row_id: int, values: dict[str, Any]) -> int:
    cols = list(values.keys())
    for name in [table, *cols]:
        if not name.replace("_", "").isalnum():
            raise ValueError(f"잘못된 식별자: {name}")
    sets = ", ".join(f"{c} = ?" for c in cols)
    return conn().execute(
        f"UPDATE {table} SET {sets} WHERE id = ?", (*[_adapt(values[c]) for c in cols], row_id)
    ).rowcount


def _adapt(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return 1 if value else 0
    return value


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """중첩 가능한 트랜잭션. 가장 바깥에서만 BEGIN/COMMIT 한다."""
    c = conn()
    depth = getattr(_local, "depth", 0)
    if depth == 0:
        c.execute("BEGIN IMMEDIATE")
    _local.depth = depth + 1
    try:
        yield c
        _local.depth -= 1
        if _local.depth == 0:
            c.execute("COMMIT")
    except BaseException:
        _local.depth -= 1
        if _local.depth == 0:
            c.execute("ROLLBACK")
        raise


def loads(value: str | None, default: Any = None) -> Any:
    if value in (None, ""):
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def migrate() -> list[str]:
    """적용되지 않은 마이그레이션을 순서대로 적용하고 적용한 파일 이름을 돌려준다."""
    c = conn()
    c.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    done = {r["name"] for r in query("SELECT name FROM schema_migrations")}
    applied = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in done:
            continue
        script = path.read_text(encoding="utf-8")
        c.execute("BEGIN IMMEDIATE")
        try:
            for statement in _split_sql(script):
                c.execute(statement)
            c.execute("INSERT INTO schema_migrations (name, applied_at) VALUES (?, ?)", (path.name, utcnow()))
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise
        applied.append(path.name)
    return applied


def _split_sql(script: str) -> list[str]:
    lines = [ln for ln in script.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
