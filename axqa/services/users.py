"""사용자·인증 업무 로직(IAM-001~007)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .. import db
from ..security import passwords, rbac
from . import audit


class AuthError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def public_user(row: dict) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "email": row["email"],
        "status": row["status"],
        "must_change_password": bool(row["must_change_password"]),
        "locked": _is_locked(row),
        "last_login_at": row["last_login_at"],
        "created_at": row["created_at"],
        "platform_roles": rbac.platform_roles(row["id"]),
    }


def _is_locked(row: dict) -> bool:
    return bool(row.get("locked_until")) and row["locked_until"] > db.utcnow()


def create_user(username: str, display_name: str, password: str, email: str | None = None,
                platform_roles: list[str] | None = None, must_change: bool = True) -> int:
    if db.one("SELECT id FROM users WHERE username = ?", [username]):
        raise AuthError("USERNAME_TAKEN", "이미 사용 중인 사용자 ID입니다.")
    errors = passwords.policy_errors(password, username)
    if errors:
        raise AuthError("WEAK_PASSWORD", " ".join(errors))
    now = db.utcnow()
    with db.transaction():
        uid = db.insert("users", {
            "username": username, "display_name": display_name, "email": email,
            "password_hash": passwords.hash_password(password), "status": "ACTIVE",
            "must_change_password": must_change, "password_changed_at": now,
            "created_at": now, "updated_at": now,
        })
        set_platform_roles(uid, platform_roles or [])
    return uid


def set_platform_roles(user_id: int, roles: list[str]) -> None:
    allowed = {"PLATFORM_ADMIN", "PROJECT_ADMIN", "QA_MANAGER", "QA_ENGINEER", "AI_ENGINEER"}
    for code in roles:
        if code not in allowed:
            raise AuthError("INVALID_ROLE", f"플랫폼 역할로 지정할 수 없습니다: {code}")
    with db.transaction():
        db.execute("DELETE FROM user_roles WHERE user_id = ?", [user_id])
        for code in roles:
            db.execute("INSERT INTO user_roles (user_id, role_id) VALUES (?, ?)", [user_id, rbac.role_id(code)])


def authenticate(username: str, password: str, max_failures: int, lock_minutes: int) -> dict:
    row = db.one("SELECT * FROM users WHERE username = ?", [username])
    if not row:
        passwords.verify_password(None, password)
        audit.log("LOGIN", "user", None, detail={"username": username}, result="FAILED")
        raise AuthError("INVALID_CREDENTIALS", "아이디 또는 비밀번호가 올바르지 않습니다.")
    actor = {"id": row["id"], "username": row["username"]}
    if row["status"] != "ACTIVE":
        audit.log("LOGIN", "user", row["id"], detail={"reason": "disabled"}, result="FAILED", actor=actor)
        raise AuthError("ACCOUNT_DISABLED", "비활성화된 계정입니다. 관리자에게 문의하세요.")
    if _is_locked(row):
        audit.log("LOGIN", "user", row["id"], detail={"reason": "locked"}, result="FAILED", actor=actor)
        raise AuthError("ACCOUNT_LOCKED", "로그인 실패가 반복되어 계정이 잠겼습니다. 잠시 후 다시 시도하세요.")
    if not passwords.verify_password(row["password_hash"], password):
        failures = row["failed_logins"] + 1
        locked_until = None
        if failures >= max_failures:
            locked_until = (datetime.now(timezone.utc) + timedelta(minutes=lock_minutes)).replace(
                microsecond=0).isoformat().replace("+00:00", "Z")
            failures = 0
        db.update("users", row["id"], {"failed_logins": failures, "locked_until": locked_until})
        audit.log("LOGIN", "user", row["id"], detail={"locked": bool(locked_until)}, result="FAILED", actor=actor)
        raise AuthError("INVALID_CREDENTIALS", "아이디 또는 비밀번호가 올바르지 않습니다.")
    db.update("users", row["id"], {"failed_logins": 0, "locked_until": None, "last_login_at": db.utcnow()})
    audit.log("LOGIN", "user", row["id"], actor=actor)
    return db.one("SELECT * FROM users WHERE id = ?", [row["id"]])


def change_password(user_id: int, current: str | None, new: str, by_admin: bool = False) -> None:
    row = db.one("SELECT * FROM users WHERE id = ?", [user_id])
    if not by_admin and not passwords.verify_password(row["password_hash"], current or ""):
        raise AuthError("INVALID_CREDENTIALS", "현재 비밀번호가 올바르지 않습니다.")
    errors = passwords.policy_errors(new, row["username"])
    if errors:
        raise AuthError("WEAK_PASSWORD", " ".join(errors))
    if not by_admin and passwords.verify_password(row["password_hash"], new):
        raise AuthError("WEAK_PASSWORD", "이전과 다른 비밀번호를 사용하세요.")
    db.update("users", user_id, {
        "password_hash": passwords.hash_password(new),
        "must_change_password": by_admin,
        "password_changed_at": db.utcnow(),
        "failed_logins": 0, "locked_until": None, "updated_at": db.utcnow(),
    })


def ensure_initial_admin(data_dir, password: str | None = None) -> str | None:
    """사용자가 한 명도 없으면 admin 계정을 만든다. 생성한 경우 초기 비밀번호를 돌려준다."""
    if db.scalar("SELECT COUNT(*) FROM users"):
        return None
    pw = password or passwords.generate_password()
    create_user("admin", "플랫폼 관리자", pw, platform_roles=["PLATFORM_ADMIN"], must_change=True)
    audit.log("BOOTSTRAP_ADMIN", "user", "admin")
    note = data_dir / "INITIAL_ADMIN_PASSWORD.txt"
    note.write_text(
        "AX-QA 초기 관리자 계정\n아이디: admin\n비밀번호: " + pw +
        "\n\n첫 로그인 시 비밀번호를 변경해야 합니다. 변경 후 이 파일을 삭제하세요.\n",
        encoding="utf-8",
    )
    try:
        import os
        os.chmod(note, 0o600)
    except OSError:
        pass
    return pw
