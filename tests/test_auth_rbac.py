"""인증·권한·데이터 격리·감사 로그 테스트 (IAM-001~007, 15.3 인수 기준)."""
from axqa import db
from axqa.services import audit

from .conftest import ADMIN_PW, Client, make_user


def test_initial_admin_must_change_password(app):
    c = Client(app)
    r = c.login("admin", ADMIN_PW)
    assert r.status_code == 200 and r.json["must_change_password"] is True
    assert c.get("/api/v1/projects").json["code"] == "PASSWORD_CHANGE_REQUIRED"


def test_login_failure_lockout(app, admin):
    make_user(admin, app, "lockme", ["QA_ENGINEER"])
    c = Client(app)
    for _ in range(5):
        assert c.login("lockme", "wrong-password").status_code == 401
    r = c.login("lockme", "User!Pass2026x")
    assert r.status_code == 403 and r.json["code"] == "ACCOUNT_LOCKED"
    uid = db.scalar("SELECT id FROM users WHERE username = 'lockme'")
    assert admin.post(f"/api/v1/users/{uid}/unlock").status_code == 200
    assert c.login("lockme", "User!Pass2026x").status_code == 200


def test_unauthenticated_and_csrf(app, admin):
    anon = Client(app)
    assert anon.get("/api/v1/projects").status_code == 401
    r = admin.c.post("/api/v1/projects", json={"project_key": "NOCSRF", "name": "x", "project_type": "SI"})
    assert r.status_code == 403 and r.json["code"] == "CSRF_FAILED"
    assert "X-Correlation-ID" in r.headers and r.json["correlationId"]


def test_weak_password_rejected(admin):
    r = admin.post("/api/v1/auth/change-password", {"current_password": "Changed!Pass2026", "new_password": "short"})
    assert r.status_code == 400 and r.json["code"] == "WEAK_PASSWORD"


def test_project_isolation(app, admin, project):
    # 다른 프로젝트 멤버는 프로젝트 존재 자체를 알 수 없다(404)
    other = make_user(admin, app, "other", ["QA_ENGINEER"])
    r = other.post("/api/v1/projects", {"project_key": "OTHER", "name": "다른 프로젝트", "project_type": "SI"})
    assert r.status_code == 201
    pid = project["id"]
    assert other.get(f"/api/v1/projects/{pid}").status_code == 404
    assert other.get(f"/api/v1/projects/{pid}/dashboard").status_code == 404
    assert other.get(f"/api/v1/projects/{pid}/defects").status_code == 404
    # 리소스 ID 로 직접 접근해도 차단
    d = admin.post(f"/api/v1/projects/{pid}/defects", {"title": "비밀 결함", "severity": "LOW"}).json
    assert other.get(f"/api/v1/defects/{d['id']}").status_code == 404
    assert other.patch(f"/api/v1/defects/{d['id']}", {"title": "변조"}).status_code == 404
    ids = [p["id"] for p in other.get("/api/v1/projects").json]
    assert pid not in ids


def test_role_permissions(app, admin, project):
    pid = project["id"]
    viewer = make_user(admin, app, "viewer1", [], pid, "VIEWER")
    dev = make_user(admin, app, "dev1", [], pid, "DEVELOPER")
    assert viewer.get(f"/api/v1/projects/{pid}/dashboard").status_code == 200
    assert viewer.post(f"/api/v1/projects/{pid}/defects", {"title": "x", "severity": "LOW"}).status_code == 403
    assert viewer.post("/api/v1/projects", {"project_key": "V1", "name": "x", "project_type": "SI"}).status_code == 403
    d = dev.post(f"/api/v1/projects/{pid}/defects", {"title": "버그", "severity": "HIGH"}).json
    # 개발자는 심각도 변경·종료 승인 불가
    assert dev.patch(f"/api/v1/defects/{d['id']}", {"severity": "LOW"}).status_code == 403
    assert dev.patch(f"/api/v1/defects/{d['id']}", {"status": "REJECTED"}).status_code == 403
    # 사용자 관리는 플랫폼 관리자만
    assert dev.get("/api/v1/users").status_code == 403


def test_disabled_user_session_revoked(app, admin, project):
    u = make_user(admin, app, "temp1", ["QA_ENGINEER"])
    assert u.get("/api/v1/auth/me").status_code == 200
    uid = db.scalar("SELECT id FROM users WHERE username = 'temp1'")
    assert admin.patch(f"/api/v1/users/{uid}", {"status": "DISABLED"}).status_code == 200
    assert u.get("/api/v1/auth/me").status_code == 401


def test_audit_chain_detects_tampering(app, admin, project):
    assert admin.get("/api/v1/audit-logs/verify").json["valid"] is True
    actions = {r["action"] for r in db.query("SELECT action FROM audit_logs")}
    assert {"LOGIN", "PASSWORD_CHANGE", "PROJECT_CREATE", "POLICY_APPROVE"} <= actions
    db.execute("UPDATE audit_logs SET action = 'TAMPERED' WHERE id = 2")
    result = audit.verify_chain()
    assert result["valid"] is False and result["broken_at_id"] == 2


def test_security_headers(app, admin):
    r = admin.get("/")
    assert r.status_code == 200
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "DENY"
