"""LDAP/AD 인증(IAM-006). 선택 기능 — `pip install ldap3`(LGPL-3.0, 순수 Python) 필요.

흐름: 서비스 계정으로 bind → user_filter 로 사용자 DN 검색 → 그 DN 과 입력 비밀번호로 bind 확인.
성공하면 로컬 사용자(auth_source=LDAP)를 만들거나 이름·이메일을 갱신한다. 비밀번호는 저장하지 않는다.
Active Directory 예: user_filter "(sAMAccountName={username})", attr_display "displayName".
"""
from __future__ import annotations

from .. import db
from ..security import crypto
from . import sysconfig

KEY = "ldap"
DEFAULT = {"enabled": False, "server_url": "", "bind_dn": "", "bind_password_ref": None, "user_base_dn": "",
           "user_filter": "(uid={username})", "attr_display": "cn", "attr_email": "mail", "start_tls": False,
           "default_platform_roles": [], "timeout_sec": 10}


class LdapError(Exception):
    pass


def config() -> dict:
    return sysconfig.get(KEY, dict(DEFAULT))


def public_config() -> dict:
    cfg = config()
    cfg["has_bind_password"] = bool(cfg.pop("bind_password_ref", None))
    return cfg


def save(data: dict, user_id: int) -> dict:
    cfg = config()
    for key in ("enabled", "server_url", "bind_dn", "user_base_dn", "user_filter", "attr_display", "attr_email",
                "start_tls", "default_platform_roles", "timeout_sec"):
        if key in data and data[key] is not None:
            cfg[key] = data[key]
    if "{username}" not in cfg["user_filter"]:
        raise LdapError("user_filter 에 {username} 자리표시자가 필요합니다.")
    if data.get("bind_password"):
        cfg["bind_password_ref"] = crypto.put_secret(data["bind_password"], cfg.get("bind_password_ref"))
    sysconfig.put(KEY, cfg, user_id)
    return public_config()


def _escape(value: str) -> str:
    """LDAP 필터 인젝션 방지(RFC 4515)."""
    out = []
    for ch in value:
        if ch in "*()\\\x00":
            out.append("\\%02x" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


def directory_lookup(cfg: dict, username: str, password: str) -> dict:
    """LDAP 서버에서 사용자 확인. 성공 시 {dn, display_name, email}. 실패 시 LdapError. (테스트에서 대체 가능)"""
    try:
        import ldap3
    except ImportError:
        raise LdapError("LDAP 연동 모듈(ldap3)이 설치되지 않았습니다. 'pip install ldap3' 후 다시 시도하세요.") from None
    if not password:
        raise LdapError("비밀번호가 필요합니다.")  # 빈 비밀번호 bind(익명 성공) 방지
    server = ldap3.Server(cfg["server_url"], connect_timeout=int(cfg.get("timeout_sec") or 10), get_info=ldap3.NONE)
    try:
        svc = ldap3.Connection(server, user=cfg.get("bind_dn") or None,
                               password=crypto.get_secret(cfg.get("bind_password_ref")) or None,
                               receive_timeout=int(cfg.get("timeout_sec") or 10))
        if cfg.get("start_tls"):
            svc.open()
            svc.start_tls()
        if not svc.bind():
            raise LdapError("LDAP 서비스 계정 bind 실패")
        flt = cfg["user_filter"].replace("{username}", _escape(username))
        svc.search(cfg["user_base_dn"], flt, attributes=[cfg["attr_display"], cfg["attr_email"]], size_limit=2)
        if len(svc.entries) != 1:
            raise LdapError("LDAP 사용자를 찾을 수 없습니다.")
        entry = svc.entries[0]
        dn = entry.entry_dn
        attrs = entry.entry_attributes_as_dict
        svc.unbind()
        user_conn = ldap3.Connection(server, user=dn, password=password)
        if cfg.get("start_tls"):
            user_conn.open()
            user_conn.start_tls()
        if not user_conn.bind():
            raise LdapError("아이디 또는 비밀번호가 올바르지 않습니다.")
        user_conn.unbind()
    except LdapError:
        raise
    except Exception as exc:  # 네트워크·프로토콜 오류
        raise LdapError(f"LDAP 연결 오류: {exc.__class__.__name__}") from None

    def first(name):
        v = attrs.get(name)
        return (v[0] if isinstance(v, list) and v else v) or None
    return {"dn": dn, "display_name": first(cfg["attr_display"]) or username, "email": first(cfg["attr_email"])}


def test_connection(cfg: dict) -> str:
    try:
        import ldap3
    except ImportError:
        raise LdapError("ldap3 미설치") from None
    server = ldap3.Server(cfg["server_url"], connect_timeout=int(cfg.get("timeout_sec") or 10))
    conn = ldap3.Connection(server, user=cfg.get("bind_dn") or None, password=crypto.get_secret(cfg.get("bind_password_ref")) or None)
    try:
        if cfg.get("start_tls"):
            conn.open()
            conn.start_tls()
        if not conn.bind():
            raise LdapError(f"bind 실패: {conn.result.get('description')}")
        conn.search(cfg["user_base_dn"], "(objectClass=*)", size_limit=1)
        return "LDAP 연결·bind 성공"
    except LdapError:
        raise
    except Exception as exc:
        raise LdapError(f"LDAP 연결 오류: {exc}") from None
    finally:
        try:
            conn.unbind()
        except Exception:
            pass


def sync_user(info: dict, username: str) -> dict:
    """LDAP 인증된 사용자를 로컬 사용자로 만들거나 갱신한다."""
    from . import audit, users
    row = db.one("SELECT * FROM users WHERE username = ?", [username])
    now = db.utcnow()
    if row:
        if row["auth_source"] != "LDAP":
            raise LdapError("같은 아이디의 로컬 계정이 있습니다. 관리자에게 문의하세요.")
        db.update("users", row["id"], {"display_name": info["display_name"][:100], "email": info["email"],
                                       "sso_subject": info["dn"], "updated_at": now})
    else:
        uid = db.insert("users", {"username": username, "display_name": info["display_name"][:100], "email": info["email"],
                                  "password_hash": None, "sso_subject": info["dn"], "auth_source": "LDAP",
                                  "status": "ACTIVE", "must_change_password": False, "password_changed_at": now,
                                  "created_at": now, "updated_at": now})
        roles = [r for r in config().get("default_platform_roles") or [] if r != "PLATFORM_ADMIN"]
        if roles:
            users.set_platform_roles(uid, roles)
        audit.log("USER_CREATE_LDAP", "user", uid, detail={"username": username, "dn": info["dn"]})
    return db.one("SELECT * FROM users WHERE username = ?", [username])
