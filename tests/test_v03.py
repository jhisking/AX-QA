"""v0.3 기능 테스트: 알림 채널·초대·MFA·LDAP·요청 제한·보존 파기·품질 계획서·템플릿/복제·필터·신뢰구간·DOCX·
RAG/Agent 지표·Phoenix span 수집·Copilot 추가 기능·LLM 사용량/대체 모델·SBOM."""
import io
import json
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from axqa import db
from axqa.security import totp
from axqa.services import channels, maintenance

from .conftest import ADMIN_PW, FIXTURES, NEW_PW, Client, drain, make_user, upload
from .test_flows import add_integration, import_file, metric


# ---------- 테스트용 SMTP·HTTP 서버 ----------
class _SMTPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        def send(line):
            self.wfile.write((line + "\r\n").encode())
        send("220 test smtp")
        data_mode, buf = False, []
        while True:
            line = self.rfile.readline()
            if not line:
                return
            text = line.decode("utf-8", "replace").rstrip("\r\n")
            if data_mode:
                if text == ".":
                    self.server.messages.append("\n".join(buf))
                    data_mode, buf = False, []
                    send("250 OK queued")
                else:
                    buf.append(text)
                continue
            cmd = text.split(" ")[0].upper()
            if cmd in ("EHLO", "HELO"):
                send("250 test")
            elif cmd == "DATA":
                data_mode = True
                send("354 end with .")
            elif cmd == "QUIT":
                send("221 bye")
                return
            else:
                send("250 OK")


class SMTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _SMTPHandler)
        self.messages = []


@pytest.fixture()
def smtp():
    server = SMTPServer()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


class _Hook(BaseHTTPRequestHandler):
    received = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _Hook.received.append({"body": json.loads(body), "sig": self.headers.get("X-AXQA-Signature")})
        self.send_response(200)
        self.end_headers()


def _decode_mail(raw: str) -> str:
    import email
    from email import policy
    msg = email.message_from_string(raw, policy=policy.default)
    return msg["Subject"] + "\n" + msg.get_content()


# ---------- 알림 채널·초대 ----------
def test_invite_email_and_notification_channels(app, admin, project, smtp):
    pid = project["id"]
    r = admin.put("/api/v1/system/smtp", {"enabled": True, "host": "127.0.0.1", "port": smtp.server_address[1],
                                           "security": "none", "from_addr": "axqa@test.local",
                                           "public_base_url": "http://axqa.test"})
    assert r.status_code == 200 and r.json["enabled"] is True
    assert admin.post("/api/v1/system/smtp/test", {"to": "ops@test.local"}).json["ok"] is True
    # 초대: 비밀번호 대신 링크 메일
    u = admin.post("/api/v1/users", {"username": "invitee", "display_name": "초대자", "email": "invitee@test.local",
                                    "platform_roles": [], "invite": True}).json
    assert u["invite_sent"] is True and "temporary_password" not in u
    assert channels.process_outbox() == 1
    mail = _decode_mail(smtp.messages[-1])
    assert "계정 초대" in mail and "http://axqa.test/#/invite/" in mail
    token = mail.split("/#/invite/")[1].split()[0]
    c = Client(app)
    assert c.c.post("/api/v1/auth/accept-invite", json={"token": token, "new_password": "short"}).status_code == 400
    ok = c.c.post("/api/v1/auth/accept-invite", json={"token": token, "new_password": "Invite!Pass2026"})
    assert ok.status_code == 200 and ok.json["username"] == "invitee"
    assert c.c.post("/api/v1/auth/accept-invite", json={"token": token, "new_password": "Invite!Pass2027"}).status_code == 400
    assert Client(app).login("invitee", "Invite!Pass2026").status_code == 200
    # 구독: 결함 배정 이메일 ON
    uid = u["id"]
    admin.post(f"/api/v1/projects/{pid}/members", {"user_id": uid, "role": "DEVELOPER"})
    c.csrf = ok.json["csrf_token"]
    prefs = c.put("/api/v1/auth/notification-prefs", {"items": [{"event_type": "DEFECT_ASSIGNED", "in_app": True, "email": True}]}).json
    assert next(i for i in prefs["items"] if i["event_type"] == "DEFECT_ASSIGNED")["email"] is True
    # 프로젝트 Webhook(서명)
    hook = HTTPServer(("127.0.0.1", 0), _Hook)
    threading.Thread(target=hook.serve_forever, daemon=True).start()
    try:
        admin.put(f"/api/v1/projects/{pid}", {"settings": {"webhook_url": f"http://127.0.0.1:{hook.server_port}/hook",
                                                           "webhook_events": ["DEFECT_CRITICAL"], "webhook_secret": "whs"}})
        proj = admin.get(f"/api/v1/projects/{pid}").json
        assert proj["settings"]["has_webhook_secret"] is True and "webhook_secret_ref" not in proj["settings"]
        admin.post(f"/api/v1/projects/{pid}/defects", {"title": "치명 오류", "severity": "CRITICAL", "assignee_id": uid})
        sent = channels.process_outbox()
        assert sent == 2  # 배정 메일 + Webhook
        assert "결함이 배정" in _decode_mail(smtp.messages[-1])
        body = _Hook.received[-1]
        assert body["body"]["event_type"] == "DEFECT_CRITICAL" and "치명 오류" in body["body"]["text"]
        import hashlib
        import hmac
        expected = hmac.new(b"whs", json.dumps(body["body"], ensure_ascii=False).encode(), hashlib.sha256).hexdigest()
        assert body["sig"] == f"sha256={expected}"
    finally:
        hook.shutdown()
    # 발송 실패 → 재시도 대기, 이력 조회
    admin.put("/api/v1/system/smtp", {"port": 1})
    channels.enqueue_email("x@test.local", "s", "b")
    channels.process_outbox()
    row = db.one("SELECT * FROM notification_outbox ORDER BY id DESC LIMIT 1")
    assert row["status"] == "PENDING" and row["attempts"] == 1 and row["last_error"]
    assert admin.get("/api/v1/system/outbox").json[0]["id"] == row["id"]


# ---------- MFA·요청 제한 ----------
def test_mfa_login_and_admin_enforcement(app, admin):
    setup = admin.post("/api/v1/auth/mfa/setup").json
    assert setup["otpauth_uri"].startswith("otpauth://totp/AX-QA%3Aadmin")
    assert admin.post("/api/v1/auth/mfa/enable", {"code": "000000"}).status_code == 400
    me = admin.post("/api/v1/auth/mfa/enable", {"code": totp.now_code(setup["secret"])}).json
    assert me["mfa_enabled"] is True
    # 로그인 시 2단계 요구
    c = Client(app)
    r = c.c.post("/api/v1/auth/login", json={"username": "admin", "password": NEW_PW})
    assert r.json == {"mfa_required": True}
    assert c.c.get("/api/v1/projects").status_code == 401  # 아직 로그인 아님
    assert c.c.post("/api/v1/auth/mfa/verify", json={"code": "123456"}).status_code == 401
    import time
    code = totp.now_code(setup["secret"], time.time() + 30)  # 다음 time step(재사용 방지 통과)
    r = c.c.post("/api/v1/auth/mfa/verify", json={"code": code})
    assert r.status_code == 200 and r.json["username"] == "admin"
    # 관리자 MFA 필수 정책 → MFA 없는 다른 관리자는 설정 전 차단
    assert admin.put("/api/v1/system/security", {"mfa_required_for_admins": True}).status_code == 200
    r = admin.post("/api/v1/users", {"username": "admin2", "display_name": "관리자2", "platform_roles": ["PLATFORM_ADMIN"]}).json
    c2 = Client(app)
    c2.login("admin2", r["temporary_password"])
    chg = c2.post("/api/v1/auth/change-password", {"current_password": r["temporary_password"], "new_password": "Zeta!Secure2026"})
    assert chg.status_code == 200, chg.json
    blocked = c2.get("/api/v1/projects")
    assert blocked.status_code == 403 and blocked.json["code"] == "MFA_SETUP_REQUIRED"
    assert c2.get("/api/v1/auth/me").json["must_setup_mfa"] is True
    assert admin.post(f"/api/v1/users/{r['id']}/reset-mfa").status_code == 200


def test_rate_limit(app, admin):
    admin.put("/api/v1/system/security", {"rate_limit_per_min": 5})
    codes = [admin.get("/api/v1/projects").status_code for _ in range(8)]
    assert 429 in codes
    from axqa.security import ratelimit
    ratelimit.reset()
    c = Client(app)
    codes = [c.c.post("/api/v1/auth/login", json={"username": "nobody", "password": "x"}).status_code for _ in range(25)]
    assert codes[-1] == 429


# ---------- LDAP ----------
def test_ldap_login_creates_local_user(app, admin, monkeypatch):
    from axqa.services import ldap_auth
    admin.put("/api/v1/system/ldap", {"enabled": True, "server_url": "ldap://ldap.test", "bind_dn": "cn=svc",
                                       "bind_password": "svcpw", "user_base_dn": "ou=people,dc=test",
                                       "default_platform_roles": ["QA_ENGINEER"]})
    cfg = admin.get("/api/v1/system/ldap").json
    assert cfg["has_bind_password"] is True and "bind_password_ref" not in cfg

    def fake(cfg, username, password):
        if username == "hong" and password == "Ldap!Pass1":
            return {"dn": "uid=hong,ou=people,dc=test", "display_name": "홍길동", "email": "hong@test"}
        raise ldap_auth.LdapError("bad")
    monkeypatch.setattr(ldap_auth, "directory_lookup", fake)
    c = Client(app)
    assert c.login("hong", "wrong").status_code == 401
    r = c.login("hong", "Ldap!Pass1")
    assert r.status_code == 200 and r.json["auth_source"] == "LDAP" and r.json["platform_roles"] == ["QA_ENGINEER"]
    assert r.json["must_change_password"] is False
    assert c.post("/api/v1/auth/change-password", {"current_password": "x", "new_password": "Other!Pass2026"}).json["code"] == "LDAP_USER"
    assert Client(app).login("admin", NEW_PW).status_code == 200  # 로컬 관리자는 계속 로컬 인증
    assert ldap_auth._escape("a*)(uid=*") == "a\\2a\\29\\28uid=\\2a"


# ---------- 보존 파기·품질 계획서·템플릿 ----------
def test_retention_purge_and_legal_hold(app, admin, project):
    pid = project["id"]
    e1 = admin.post(f"/api/v1/projects/{pid}/evidence", data={"file": (io.BytesIO(b"log1"), "a.txt")}).json
    e2 = admin.post(f"/api/v1/projects/{pid}/evidence", data={"file": (io.BytesIO(b"log2"), "b.txt")}).json
    db.execute("UPDATE evidence SET retention_until = '2000-01-01' WHERE id IN (?, ?)", [e1["id"], e2["id"]])
    admin.put(f"/api/v1/projects/{pid}", {"settings": {"legal_hold": True}})
    r = admin.post("/api/v1/system/maintenance/run").json
    assert r["evidence_purged"] == 0 and r["legal_hold_skipped"] == 2
    admin.put(f"/api/v1/projects/{pid}", {"settings": {"legal_hold": False}})
    r = maintenance.run(force=True)
    assert r["evidence_purged"] == 2
    row = db.one("SELECT * FROM evidence WHERE id = ?", [e1["id"]])
    assert row["purged_at"] and row["sha256"]  # 메타데이터·해시는 보존
    assert admin.get(f"/api/v1/evidence/{e1['id']}/download").status_code == 404
    assert db.scalar("SELECT COUNT(*) FROM audit_logs WHERE action = 'EVIDENCE_PURGE'") == 2


def test_quality_plan_versions(app, admin, project):
    pid = project["id"]
    r = admin.post(f"/api/v1/projects/{pid}/quality-plans", data={"title": "품질보증계획서", "change_reason": "최초",
                                                                 "file": (io.BytesIO(b"plan v1"), "plan.docx")})
    assert r.status_code == 201 and r.json["version"] == 1 and r.json["evidence_id"]
    admin.post(f"/api/v1/quality-plans/{r.json['id']}/approve")
    r2 = admin.post(f"/api/v1/projects/{pid}/quality-plans", data={"title": "품질보증계획서", "change_reason": "범위 변경"}).json
    admin.post(f"/api/v1/quality-plans/{r2['id']}/approve")
    plans = admin.get(f"/api/v1/projects/{pid}/quality-plans").json
    assert [(p["version"], p["status"]) for p in plans] == [(2, "APPROVED"), (1, "RETIRED")]
    viewer = make_user(admin, app, "planviewer", [], pid, "VIEWER")
    assert viewer.post(f"/api/v1/projects/{pid}/quality-plans", data={"title": "x", "change_reason": "y"}).status_code == 403


def test_project_template_and_copy(app, admin, project):
    tpls = {t["code"]: t for t in admin.get("/api/v1/project-templates").json}
    assert "AI_AGENT" in tpls
    # 기본(AX → AX_RAG): 스위트·환경 생성
    suites = admin.get(f"/api/v1/projects/{project['id']}/test-suites").json
    assert {s["test_type"] for s in suites} >= {"LLM", "RAG"}
    assert len(admin.get(f"/api/v1/projects/{project['id']}/environments").json) == 4
    req = admin.post(f"/api/v1/projects/{project['id']}/requirements", {"requirement_key": "R1", "title": "요구"}).json
    admin.post(f"/api/v1/test-suites/{suites[0]['id']}/cases", {"title": "케이스", "requirement_id": req["id"]})
    r = admin.post("/api/v1/projects", {"project_key": "COPY1", "name": "복제", "project_type": "SI",
                                        "copy_from_project_id": project["id"]})
    assert r.status_code == 201
    nid = r.json["id"]
    assert len(admin.get(f"/api/v1/projects/{nid}/test-suites").json) == len(suites)
    cases = admin.get(f"/api/v1/test-suites/{admin.get(f'/api/v1/projects/{nid}/test-suites').json[0]['id']}/cases").json
    new_req = admin.get(f"/api/v1/projects/{nid}/requirements").json[0]
    assert cases[0]["requirement_id"] == new_req["id"]  # 요구사항 연결도 새 프로젝트 기준
    assert admin.get(f"/api/v1/projects/{nid}/policies").json[0]["template_code"] == "AX_RAG"
    assert admin.post("/api/v1/projects", {"project_key": "BADT", "name": "x", "project_type": "SI",
                                           "template_code": "NOPE"}).status_code == 400


# ---------- 필터·신뢰구간·DOCX ----------
def test_dashboard_filters_ci_and_docx(app, admin, project):
    pid = project["id"]
    a = add_integration(admin, pid, "GENERIC_JUNIT", display_name="A")
    b = add_integration(admin, pid, "GENERIC_JUNIT", display_name="B")
    import_file(admin, app, a, "junit.xml", commit_sha="aaa111")
    import_file(admin, app, b, "playwright-report.json") if False else None
    x = upload(admin, f"/api/v1/integrations/{b['id']}/import", FIXTURES / "junit.xml", commit_sha="bbb222")
    drain(app)
    assert x.status_code == 202
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    func = metric(d, "FUNC_PASS_RATE")
    assert (func["numerator"], func["denominator"]) == (4, 6) and func["ci95"][0] < 66.67 < func["ci95"][1]
    assert func["small_sample"] is True and func["sample_size"] == 6
    only_a = metric(admin.get(f"/api/v1/projects/{pid}/dashboard?integration_id={a['id']}").json, "FUNC_PASS_RATE")
    assert only_a["denominator"] == 3
    by_commit = metric(admin.get(f"/api/v1/projects/{pid}/dashboard?commit_sha=bbb").json, "FUNC_PASS_RATE")
    assert by_commit["denominator"] == 3
    assert admin.get(f"/api/v1/projects/{pid}/dashboard?integration_id=99999").status_code == 400
    rep = admin.post(f"/api/v1/projects/{pid}/reports", {"report_type": "PROJECT_SUMMARY", "format": "DOCX"}).json
    drain(app)
    dl = admin.get(f"/api/v1/reports/{rep['id']}/download")
    assert dl.status_code == 200 and dl.data[:2] == b"PK"
    from docx import Document
    text = "\n".join(p.text for p in Document(io.BytesIO(dl.data)).paragraphs)
    assert "제한사항" in text


# ---------- RAG·Agent 지표 ----------
def test_rag_ranking_and_agent_trace_metrics(app, admin, project):
    pid = project["id"]
    std = add_integration(admin, pid, "GENERIC_AI_JSON")
    job = import_file(admin, app, std, "ai-rag-agent.json")
    ms = {m["metric_code"]: m for m in admin.get(f"/api/v1/ai-evaluations/{job['result']['evaluation_id']}").json["measurements"]}
    # R-1: P@3 = 2/3, R@3 = 1, RR = 1, nDCG = (1 + 1/2) / (1 + 1/log2(3)) ; R-2: 0
    import math
    assert round(ms["RAG_PRECISION_AT_K"]["value"], 2) == round((2 / 3 + 0) / 2 * 100, 2)
    assert ms["RAG_RECALL_AT_K"]["value"] == 50.0 and ms["RAG_MRR"]["value"] == 50.0
    ndcg = (1 + 1 / math.log2(4)) / (1 + 1 / math.log2(3))
    assert round(ms["RAG_NDCG"]["value"], 2) == round(ndcg / 2 * 100, 2)
    assert ms["SOURCE_ACCURACY"]["value"] == 50.0 and ms["REFUSAL_ACCURACY"]["value"] == 100.0
    # A-1: 도구 순서 LCS(search,submit)=2 / max(3,3) → 66.7%, 목표 미달성, 과도 호출 1, HITL 미준수, 무단 작업 1
    assert round(ms["TOOL_CALL_ACCURACY"]["value"], 1) == 66.7
    assert ms["AGENT_TASK_SUCCESS"]["value"] == 0.0 and ms["AGENT_EXCESSIVE_STEPS"]["value"] == 1
    assert ms["AGENT_HITL_COMPLIANCE"]["value"] == 0.0 and ms["AGENT_UNAUTHORIZED_ACTIONS"]["value"] == 1
    results = admin.get(f"/api/v1/ai-evaluations/{job['result']['evaluation_id']}/results").json
    assert any(r["metric_code"] == "RAG_NDCG" and r["case_key"] == "R-1" for r in results)


# ---------- Phoenix span 수집 ----------
class _Phoenix(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/v1/projects?"):
            if self.headers.get("Authorization") != "Bearer phx-key":
                self.send_response(401)
                self.end_headers()
                return
            body = b'{"data": []}'
        elif self.path.startswith("/v1/projects/rag-app/spans"):
            cursor = "c2" if "cursor=" not in self.path else None
            base = 0 if cursor else 2
            spans = [{"id": f"s{i}", "name": "llm", "context": {"trace_id": f"t{i}", "span_id": f"s{i}"}, "span_kind": "LLM",
                      "parent_id": None, "start_time": "2026-12-03T00:00:00+00:00",
                      "end_time": f"2026-12-03T00:00:0{i + 1}+00:00", "status_code": "ERROR" if i == 3 else "OK",
                      "attributes": {"llm": {"token_count": {"total": 100 * (i + 1)}}}} for i in range(base, base + 2)]
            body = json.dumps({"data": spans, "next_cursor": cursor}).encode()
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)


def test_phoenix_span_collect(app, admin, project):
    server = HTTPServer(("127.0.0.1", 0), _Phoenix)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        pid = project["id"]
        ph = add_integration(admin, pid, "PHOENIX", endpoint=f"http://127.0.0.1:{server.server_port}",
                             config={"phoenix_project": "rag-app"})
        r = admin.post(f"/api/v1/integrations/{ph['id']}/test-connection").json
        assert r["status"] == "ERROR" and "API 키" in r["message"]  # /healthz 만으로 연결 성공 처리하지 않음
        admin.put(f"/api/v1/integrations/{ph['id']}", {"secret": "phx-key"})
        assert admin.post(f"/api/v1/integrations/{ph['id']}/test-connection").json["status"] == "CONNECTED"
        job = admin.post(f"/api/v1/integrations/{ph['id']}/collect", {}).json
        drain(app)
        job = admin.get(f"/api/v1/jobs/{job['id']}").json
        assert job["status"] == "SUCCEEDED", job
        assert job["result"]["summary"]["spans"] == 4 and job["result"]["summary"]["traces"] == 4
        d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
        assert metric(d, "AI_ERROR_RATE")["value"] == 25.0
        assert metric(d, "AI_LATENCY_P95_MS")["value"] == 4000.0
        kp = {k["metric_code"]: k for k in d["ax_kpis"]}
        assert kp["AI_LATENCY_P95_MS"]["value"] == 4000.0
    finally:
        server.shutdown()


# ---------- Copilot 추가 기능·LLM 게이트웨이 ----------
class _LLM(BaseHTTPRequestHandler):
    fail_primary = False
    calls = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _LLM.calls.append(body["model"])
        if _LLM.fail_primary and body["model"] == "primary":
            self.send_response(500)
            self.end_headers()
            return
        prompt = body["messages"][1]["content"]
        if "테스트 데이터" in prompt:
            content = {"data_sets": [{"category": "경계값", "values": {"age": 0}, "expected": "오류", "reason": "하한"}]}
        elif "지표 변화" in prompt:
            content = {"summary": "통과율 하락", "explanations": [{"metric": "기능", "possible_causes": ["신규 실패"], "check": "실행 로그"}]}
        else:
            content = {"summary": "위험 정리", "risks": [{"item": "필수 지표 미측정", "priority": "HIGH", "reason": "-", "action": "-"}]}
        out = {"model": body["model"], "message": {"role": "assistant", "content": json.dumps(content, ensure_ascii=False)},
               "prompt_eval_count": 120, "eval_count": 30}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(out).encode())


def test_copilot_new_functions_usage_and_fallback(app, admin, project):
    server = HTTPServer(("127.0.0.1", 0), _LLM)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        pid = project["id"]
        admin.put("/api/v1/system/llm", {"enabled": True, "provider": "ollama", "base_url": f"http://127.0.0.1:{server.server_port}",
                                          "model": "primary", "internal": True, "cost_per_1k_input": 1.0,
                                          "cost_per_1k_output": 2.0, "fallback_model": "backup"})
        admin.put(f"/api/v1/projects/{pid}", {"settings": {"copilot_enabled": True}})
        suite = admin.get(f"/api/v1/projects/{pid}/test-suites").json[0]
        case = admin.post(f"/api/v1/test-suites/{suite['id']}/cases", {"title": "나이 입력", "input_data": "age"}).json
        s = admin.post("/api/v1/copilot/test-data", {"test_case_id": case["id"]}).json
        assert s["status"] == "PROPOSED" and s["content"]["data_sets"][0]["category"] == "경계값"
        assert s["tokens_in"] == 120 and s["cost"] == round(120 / 1000 * 1 + 30 / 1000 * 2, 6)
        # 지표 변화: 스냅샷 2개 필요
        assert admin.post("/api/v1/copilot/metric-change", {"project_id": pid}).json["status"] == "ERROR"
        admin.post(f"/api/v1/projects/{pid}/quality-snapshots")
        admin.post(f"/api/v1/projects/{pid}/defects", {"title": "d", "severity": "CRITICAL"})
        mc = admin.post("/api/v1/copilot/metric-change", {"project_id": pid}).json
        assert mc["status"] == "PROPOSED" and any(c["metric"] == "미해결 Critical 결함 수" for c in mc["content"]["changes"])
        # 기본 모델 장애 → 대체 모델
        _LLM.fail_primary = True
        rr = admin.post("/api/v1/copilot/risk-review", {"project_id": pid}).json
        assert rr["status"] == "PROPOSED" and rr["model_name"] == "backup"
        assert rr["content"]["checks"]["open_critical_defects"]
        usage = admin.get("/api/v1/system/llm/usage").json
        assert sum(u["fallback_calls"] for u in usage) == 1 and sum(u["calls"] for u in usage) >= 4
    finally:
        _LLM.fail_primary = False
        server.shutdown()


def test_sbom_tool(tmp_path):
    import subprocess
    import sys
    out = tmp_path / "sbom.json"
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, str(root / "tools" / "gen_sbom.py"), "-r", str(root / "requirements.txt"), "-o", str(out)],
                   check=True, capture_output=True)
    bom = json.loads(out.read_text(encoding="utf-8"))
    names = {c["name"].lower() for c in bom["components"]}
    assert bom["bomFormat"] == "CycloneDX" and {"flask", "cryptography", "openpyxl"} <= names
