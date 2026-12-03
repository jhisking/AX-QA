"""비밀번호 해시·정책."""
from __future__ import annotations

import re
import secrets
import string

from werkzeug.security import check_password_hash, generate_password_hash

MIN_LENGTH = 10


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:
        return False
    return check_password_hash(password_hash, password)


def policy_errors(password: str, username: str = "") -> list[str]:
    errors = []
    if len(password) < MIN_LENGTH:
        errors.append(f"비밀번호는 {MIN_LENGTH}자 이상이어야 합니다.")
    classes = sum(bool(re.search(p, password)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    if classes < 3:
        errors.append("영문 대문자·소문자·숫자·특수문자 중 3종류 이상을 포함해야 합니다.")
    if username and username.lower() in password.lower():
        errors.append("비밀번호에 사용자 ID를 포함할 수 없습니다.")
    return errors


def generate_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        value = "".join(secrets.choice(alphabet) for _ in range(12)) + secrets.choice("!@#$%^&*")
        if not policy_errors(value):
            return value
