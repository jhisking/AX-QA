"""비밀정보(API 키·토큰·비밀번호) 암호화 저장.

- 대칭키(Fernet, AES-128-CBC + HMAC-SHA256)로 암호화하여 secrets 테이블에 저장한다.
- 마스터 키는 DB와 분리된 파일(AXQA_MASTER_KEY_FILE)에 둔다. 운영 환경에서는
  이 파일을 별도 권한·백업 정책으로 관리하거나 Vault/KMS 연계로 교체한다.
- 업무 테이블에는 secret ref(문자열)만 저장하고, 화면·API로 평문을 다시 노출하지 않는다.
"""
from __future__ import annotations

import os
import secrets as pysecrets
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .. import db

_fernet: Fernet | None = None


def init(master_key_file: Path) -> None:
    global _fernet
    master_key_file.parent.mkdir(parents=True, exist_ok=True)
    if not master_key_file.exists():
        master_key_file.write_bytes(Fernet.generate_key())
        try:
            os.chmod(master_key_file, 0o600)
        except OSError:
            pass
    _fernet = Fernet(master_key_file.read_bytes().strip())


def _f() -> Fernet:
    if _fernet is None:
        raise RuntimeError("암호화 모듈이 초기화되지 않았습니다.")
    return _fernet


def put_secret(value: str, ref: str | None = None) -> str:
    """값을 암호화해 저장하고 ref를 돌려준다. ref를 주면 기존 값을 교체(rotate)한다."""
    token = _f().encrypt(value.encode("utf-8")).decode("ascii")
    if ref and db.one("SELECT id FROM secrets WHERE ref = ?", [ref]):
        db.execute("UPDATE secrets SET ciphertext = ?, rotated_at = ? WHERE ref = ?", [token, db.utcnow(), ref])
        return ref
    ref = ref or f"sec_{pysecrets.token_hex(12)}"
    db.insert("secrets", {"ref": ref, "ciphertext": token, "created_at": db.utcnow()})
    return ref


def get_secret(ref: str | None) -> str | None:
    if not ref:
        return None
    row = db.one("SELECT ciphertext FROM secrets WHERE ref = ?", [ref])
    if not row:
        return None
    try:
        return _f().decrypt(row["ciphertext"].encode("ascii")).decode("utf-8")
    except InvalidToken as exc:  # 마스터 키가 바뀐 경우
        raise RuntimeError("비밀정보 복호화 실패: 마스터 키를 확인하세요.") from exc


def delete_secret(ref: str | None) -> None:
    if ref:
        db.execute("DELETE FROM secrets WHERE ref = ?", [ref])
