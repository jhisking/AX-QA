"""API 공통: 오류 형식, 입력 검증, 권한 확인, 페이지네이션.

엔드포인트 작성 규칙
1) 프로젝트 데이터는 반드시 require_project(project_id, "권한")로 먼저 확인한다.
2) 다른 리소스(id)로 접근하는 경우 load_owned(table, id, "권한")를 사용한다.
   → 리소스의 project_id로 권한을 확인하므로 프로젝트 간 데이터 격리가 보장된다.
3) 입력은 Body 클래스로 검증한다. 검증되지 않은 dict를 그대로 DB에 넣지 않는다.
"""
from __future__ import annotations

from typing import Any, Iterable

from flask import g, request

from .. import db
from ..security import rbac
from ..services import api_tokens


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: list | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or []


def not_found(what: str = "리소스") -> ApiError:
    return ApiError(404, "NOT_FOUND", f"{what}를 찾을 수 없습니다.")


def forbidden(perm: str) -> ApiError:
    return ApiError(403, "FORBIDDEN", f"권한이 없습니다: {perm}")


def current_user() -> dict:
    user = getattr(g, "user", None)
    if not user:
        raise ApiError(401, "UNAUTHENTICATED", "로그인이 필요합니다.")
    return user


def require_platform(perm: str) -> dict:
    user = current_user()
    if getattr(g, "api_token", None) or perm not in rbac.platform_permissions(user["id"]):
        raise forbidden(perm)
    return user


def require_project(project_id: int, perm: str = "project.read") -> dict:
    """프로젝트 접근 확인. 멤버가 아니면 404(존재 노출 방지), 권한이 없으면 403."""
    user = current_user()
    project = db.one("SELECT * FROM projects WHERE id = ? AND deleted_at IS NULL", [project_id])
    if not project:
        raise not_found("프로젝트")
    perms = rbac.project_permissions(user["id"], project_id)
    token = getattr(g, "api_token", None)
    if token is not None:
        # CI 토큰: 발급된 프로젝트에서만, 제한된 권한 ∩ 발급자 권한
        perms = set() if token["project_id"] != project_id else perms & api_tokens.TOKEN_PERMISSIONS
    if not perms:
        raise not_found("프로젝트")
    if perm not in perms:
        raise forbidden(perm)
    project["settings"] = db.loads(project.pop("settings_json"), {})
    g.project_permissions = perms
    return project


_OWNED_TABLES = {
    "tool_integrations", "environments", "test_suites", "requirements", "test_runs", "defects",
    "evidence", "jobs", "reports", "ai_datasets", "ai_evaluations", "quality_policies", "findings",
    "ai_suggestions", "quality_snapshots", "quality_plans", "ui_screens", "business_flows", "test_checklists",
}


def load_owned(table: str, row_id: int, perm: str) -> dict:
    """project_id 컬럼을 가진 리소스를 읽고 해당 프로젝트 권한을 확인한다."""
    if table not in _OWNED_TABLES:
        raise ValueError(table)
    row = db.one(f"SELECT * FROM {table} WHERE id = ?", [row_id])
    if not row or row.get("deleted_at"):
        raise not_found()
    try:
        require_project(row["project_id"], perm)
    except ApiError as exc:
        if exc.status == 404:
            raise not_found() from None
        raise
    return row


def has_perm(perm: str) -> bool:
    return perm in getattr(g, "project_permissions", set())


# ---------- 입력 검증 ----------
class Body:
    """요청 JSON 검증 헬퍼. 오류를 모아 400으로 한 번에 돌려준다."""

    def __init__(self, data: dict | None = None):
        if data is None:
            data = request.get_json(silent=True)
        if data is None:
            data = {}
        if not isinstance(data, dict):
            raise ApiError(400, "INVALID_BODY", "JSON 객체가 필요합니다.")
        self.data = data
        self.errors: list[dict] = []

    def has(self, name: str) -> bool:
        return name in self.data

    def _err(self, name: str, msg: str) -> None:
        self.errors.append({"field": name, "message": msg})

    def str(self, name: str, required: bool = False, max_len: int = 500, default: Any = None,
            choices: Iterable[str] | None = None) -> Any:
        value = self.data.get(name, default)
        if value is None or (isinstance(value, str) and value.strip() == ""):
            if required:
                self._err(name, "필수 항목입니다.")
            return default if value is None else (None if not required else value)
        if not isinstance(value, str):
            value = str(value)
        value = value.strip()
        if len(value) > max_len:
            self._err(name, f"{max_len}자 이하여야 합니다.")
        if choices is not None and value not in choices:
            self._err(name, f"허용 값: {', '.join(choices)}")
        return value

    def int(self, name: str, required: bool = False, default: Any = None, min_value: int | None = None,
            max_value: int | None = None) -> Any:
        value = self.data.get(name, default)
        if value is None or value == "":
            if required:
                self._err(name, "필수 항목입니다.")
            return default
        try:
            value = int(value)
        except (TypeError, ValueError):
            self._err(name, "정수여야 합니다.")
            return default
        if min_value is not None and value < min_value:
            self._err(name, f"{min_value} 이상이어야 합니다.")
        if max_value is not None and value > max_value:
            self._err(name, f"{max_value} 이하여야 합니다.")
        return value

    def float(self, name: str, required: bool = False, default: Any = None) -> Any:
        value = self.data.get(name, default)
        if value is None or value == "":
            if required:
                self._err(name, "필수 항목입니다.")
            return default
        try:
            return float(value)
        except (TypeError, ValueError):
            self._err(name, "숫자여야 합니다.")
            return default

    def bool(self, name: str, default: bool = False) -> bool:
        value = self.data.get(name, default)
        if isinstance(value, bool):
            return value
        return str(value).lower() in ("1", "true", "yes", "on")

    def obj(self, name: str, default: Any = None) -> Any:
        value = self.data.get(name, default)
        if value is not None and not isinstance(value, (dict, list)):
            self._err(name, "객체 또는 배열이어야 합니다.")
            return default
        return value

    def date(self, name: str, required: bool = False) -> Any:
        value = self.str(name, required=required, max_len=30)
        if value:
            import re
            if not re.match(r"^\d{4}-\d{2}-\d{2}", value):
                self._err(name, "YYYY-MM-DD 형식이어야 합니다.")
        return value

    def check(self) -> None:
        if self.errors:
            raise ApiError(400, "VALIDATION_FAILED", "입력값을 확인하세요.", self.errors)


# ---------- 페이지네이션 ----------
def paginate(sql: str, params: list, sortable: dict[str, str], default_sort: str) -> dict:
    """sql은 SELECT ... FROM ... WHERE ... (ORDER/LIMIT 제외). sort는 허용 목록으로만 매핑한다."""
    try:
        page = max(int(request.args.get("page", 1)), 1)
        size = min(max(int(request.args.get("size", 20)), 1), 500)
    except ValueError:
        raise ApiError(400, "INVALID_PAGINATION", "page, size는 정수여야 합니다.") from None
    sort_arg = request.args.get("sort", default_sort)
    field, _, direction = sort_arg.partition(",")
    column = sortable.get(field) or sortable[default_sort.split(",")[0]]
    direction = "ASC" if direction.lower() == "asc" else "DESC"
    total = db.scalar(f"SELECT COUNT(*) FROM ({sql})", params)
    items = db.query(f"{sql} ORDER BY {column} {direction} LIMIT ? OFFSET ?", [*params, size, (page - 1) * size])
    return {"items": items, "page": page, "size": size, "total": total}


def arg_int(name: str) -> int | None:
    value = request.args.get(name)
    if value in (None, ""):
        return None
    try:
        return int(value)
    except ValueError:
        raise ApiError(400, "INVALID_PARAM", f"{name}는 정수여야 합니다.") from None
