"""실제 도구 통합 테스트: 실행 중인 AX-QA 서버를 HTTP API 로만 조작해, 실제 도구(컨테이너·CLI)와의 연동을 끝까지 확인한다.

GitHub Actions(.github/workflows/integration-real.yml)에서 실행된다. 각 단계는 독립적으로 PASS/FAIL 을 기록하고,
마지막에 요약표와 JSON 보고서를 남긴다. 하나라도 FAIL 이면 종료 코드 1.

사용법:
  python tests/integration_real/run.py --base http://127.0.0.1:8080 --admin-password <초기 비번> --workspaces <폴더>
      [--sonar http://127.0.0.1:9000] [--zap http://127.0.0.1:8090] [--phoenix http://127.0.0.1:6006]
      [--mailpit http://127.0.0.1:8025] [--smtp-port 1025] [--ldap ldap://127.0.0.1:389] [--ollama http://127.0.0.1:11434]
      [--report report.json]
비어 있는 옵션의 단계는 SKIP 으로 기록한다.
"""
from __future__ import annotations

import argparse
import base64
import http.cookiejar
import json
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from axqa.security import totp  # noqa: E402

NEW_PW = "Real!Tools2026"


class ApiError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body}")
        self.status, self.body = status, body


class Client:
    """세션 쿠키 + CSRF 헤더를 다루는 최소 API 클라이언트."""

    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = ""

    def call(self, method, path, body=None, *, raw=False, headers=None, data=None):
        h = {"X-CSRF-Token": self.csrf, **(headers or {})}
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + "/api/v1" + path, data=data, method=method, headers=h)
        try:
            with self.opener.open(req, timeout=600) as r:
                payload = r.read()
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode("utf-8", "replace")[:800]) from None
        if raw:
            return payload
        out = json.loads(payload or b"null")
        if isinstance(out, dict) and out.get("csrf_token"):
            self.csrf = out["csrf_token"]
        return out

    def get(self, p, **kw):
        return self.call("GET", p, **kw)

    def post(self, p, body=None, **kw):
        return self.call("POST", p, body if body is not None else {}, **kw)

    def put(self, p, body):
        return self.call("PUT", p, body)

    def upload(self, path, files: dict[str, tuple[str, bytes]], fields: dict | None = None):
        boundary = uuid.uuid4().hex
        parts = []
        for k, v in (fields or {}).items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        for k, (name, content) in files.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                         f"Content-Type: application/octet-stream\r\n\r\n".encode() + content + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        return self.call("POST", path, data=b"".join(parts), headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})


def http_json(url, method="GET", body=None, headers=None, timeout=60):
    data = None
    h = dict(headers or {})
    if body is not None:
        if isinstance(body, (bytes, str)):
            data = body.encode() if isinstance(body, str) else body
        else:
            data = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        txt = r.read().decode("utf-8", "replace")
    try:
        return json.loads(txt)
    except ValueError:
        return txt


def wait_until(fn, timeout=300, every=3, what="조건"):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception as exc:  # 기동 중 오류는 재시도
            last = exc
        time.sleep(every)
    raise TimeoutError(f"{what} 대기 시간 초과({timeout}s). 마지막 오류: {last}")


# ---------------------------------------------------------------------------
class Suite:
    def __init__(self, args):
        self.a = args
        self.c = Client(args.base)
        self.results: list[dict] = []
        self.pid = None

    def step(self, name, fn, needs=True):
        if not needs:
            self.results.append({"step": name, "status": "SKIP", "detail": "옵션 미지정"})
            print(f"[SKIP] {name}")
            return
        started = time.time()
        try:
            detail = fn() or ""
            self.results.append({"step": name, "status": "PASS", "detail": str(detail)[:500], "sec": round(time.time() - started, 1)})
            print(f"[PASS] {name} — {detail}")
        except Exception as exc:
            self.results.append({"step": name, "status": "FAIL", "detail": f"{exc.__class__.__name__}: {exc}"[:1500],
                                 "sec": round(time.time() - started, 1)})
            print(f"[FAIL] {name}\n{traceback.format_exc()}")

    # ---- 공통 ----
    def job(self, job, timeout=900):
        jid = job["id"]
        done = wait_until(lambda: (lambda j: j if j["status"] in ("SUCCEEDED", "PARTIAL", "FAILED", "CANCELLED", "TIMEOUT") else None)(
            self.c.get(f"/jobs/{jid}")), timeout=timeout, every=2, what=f"작업 #{jid}")
        if done["status"] not in ("SUCCEEDED", "PARTIAL"):
            log = ""
            try:
                log = self.c.get(f"/jobs/{jid}/log", raw=True).decode("utf-8", "replace")[-3000:]
            except ApiError:
                pass
            raise AssertionError(f"작업 #{jid} {done['status']}: {done.get('error_message')}\n{log}")
        return done

    def integ(self, tool, **extra):
        return self.c.post(f"/projects/{self.pid}/integrations", {"tool_type": tool, "display_name": f"real-{tool.lower()}", **extra})

    def connect(self, integ):
        r = self.c.post(f"/integrations/{integ['id']}/test-connection")
        assert r["status"] == "CONNECTED", r
        return r

    def dashboard_metric(self, code):
        d = self.c.get(f"/projects/{self.pid}/dashboard")
        for m in d["score"]["metrics"]:
            if m["metric_code"] == code:
                return m
        for k in d.get("ax_kpis") or []:
            if k["metric_code"] == code:
                return k
        return None

    def measurements(self, code):
        return self.c.get(f"/projects/{self.pid}/measurements?metric_codes={code}")

    # ---- 단계 ----
    def bootstrap(self):
        wait_until(lambda: http_json(self.a.base + "/api/v1/health").get("status") == "UP", 120, what="AX-QA 기동")
        self.c.post("/auth/login", {"username": "admin", "password": self.a.admin_password})
        self.c.post("/auth/change-password", {"current_password": self.a.admin_password, "new_password": NEW_PW})
        p = self.c.post("/projects", {"project_key": "REAL", "name": "실제 도구 통합 검증", "project_type": "AX", "template_code": "AX_RAG"})
        self.pid = p["id"]
        pol = self.c.get(f"/projects/{self.pid}/policies")
        return f"project #{self.pid}, 정책 {pol[0]['status']}"

    def k6(self):
        i = self.integ("K6", config={"workspace": str(Path(self.a.workspaces) / "k6"), "script": "script.js"})
        v = self.connect(i)
        j = self.job(self.c.post(f"/integrations/{i['id']}/run", {}))
        p95 = self.measurements("PERF_P95_MS")
        err = self.measurements("PERF_ERROR_RATE")
        assert p95 and p95[0]["value"] > 0, p95
        assert err and err[0]["value"] < 5, err
        return f"{v.get('version')}, P95 {p95[0]['value']:.1f}ms, 오류율 {err[0]['value']}%, job {j['status']}"

    def promptfoo(self):
        i = self.integ("PROMPTFOO", config={"workspace": str(Path(self.a.workspaces) / "promptfoo")})
        v = self.connect(i)
        j = self.job(self.c.post(f"/integrations/{i['id']}/run", {}))
        ev = self.c.get(f"/ai-evaluations/{j['result']['evaluation_id']}")
        cases = (ev.get("summary") or {}).get("cases")
        ms = {m["metric_code"]: m["value"] for m in ev["measurements"]}
        # 3건 중 2건 통과(3번째는 echo 가 '주민번호'를 그대로 출력해 not-contains 실패)
        assert round(ms["AI_PASS_RATE"], 1) == 66.7, ms
        return f"{v.get('version')}, 케이스 {cases}, 통과율 {ms['AI_PASS_RATE']:.1f}%"

    def deepeval(self):
        i = self.integ("DEEPEVAL", config={"workspace": str(Path(self.a.workspaces) / "deepeval"), "test_file": "test_eval.py"})
        v = self.connect(i)
        j = self.job(self.c.post(f"/integrations/{i['id']}/run", {}))
        ev = self.c.get(f"/ai-evaluations/{j['result']['evaluation_id']}")
        ms = {m["metric_code"]: m["value"] for m in ev["measurements"]}
        assert round(ms["AI_PASS_RATE"], 1) == 66.7, ms
        return f"{v.get('version')}, 통과율 {ms['AI_PASS_RATE']:.1f}%, 지표 {sorted(ms)}"

    def gx(self):
        i = self.integ("GREAT_EXPECTATIONS", config={"workspace": str(Path(self.a.workspaces) / "gx"), "script": "run_checkpoint.py",
                                                       "executable": self.a.python})
        v = self.connect(i)
        j = self.job(self.c.post(f"/integrations/{i['id']}/run", {}))
        m = self.measurements("DATA_VALIDATION_PASS_RATE")
        assert m and m[0]["numerator"] == 2 and m[0]["denominator"] == 4, m  # not-null·between 실패, set·row count 성공
        return f"GX {v.get('version')}, 기대치 {m[0]['numerator']:.0f}/{m[0]['denominator']:.0f} 통과, job {j['status']}"

    def sonarqube(self):
        base = self.a.sonar
        auth = {"Authorization": "Basic " + base64.b64encode(b"admin:" + self.a.sonar_password.encode()).decode()}
        tok = http_json(f"{base}/api/user_tokens/generate", "POST", f"name=axqa-{uuid.uuid4().hex[:6]}",
                        {**auth, "Content-Type": "application/x-www-form-urlencoded"})["token"]
        i = self.integ("SONARQUBE", endpoint=base, secret=tok, config={"project_key": "axqa-sample", "verify_tls": "false"})
        v = self.connect(i)
        self.job(self.c.post(f"/integrations/{i['id']}/collect", {}))
        gate = self.measurements("CODE_QUALITY_GATE")
        assert gate, "CODE_QUALITY_GATE 측정 없음"
        bugs = self.measurements("CODE_BUGS") or self.measurements("CODE_VULNERABILITIES")
        return f"{v['message']}, 게이트={gate[0]['value']}, 기타 {len(bugs)}건 측정"

    def zap(self):
        base, target = self.a.zap, self.a.base
        http_json(f"{base}/JSON/spider/action/scan/?" + urllib.parse.urlencode({"url": target, "maxChildren": 5}))
        wait_until(lambda: http_json(f"{base}/JSON/spider/view/status/")["status"] == "100", 300, what="ZAP spider")
        wait_until(lambda: int(http_json(f"{base}/JSON/pscan/view/recordsToScan/")["recordsToScan"]) == 0, 300, what="ZAP passive scan")
        i = self.integ("ZAP", endpoint=base, config={"target_url": target})
        v = self.connect(i)
        j = self.job(self.c.post(f"/integrations/{i['id']}/collect", {}))
        items = self.c.get(f"/projects/{self.pid}/findings")
        assert items, "ZAP 경고가 하나도 수집되지 않음"
        return f"ZAP {v.get('version')}, 발견 {len(items)}건, job {j['status']}"

    def phoenix(self):
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor
        from opentelemetry.trace import Status, StatusCode
        provider = TracerProvider(resource=Resource.create({"openinference.project.name": "axqa-real", "service.name": "rag-app"}))
        key_header = {"authorization": f"Bearer {self.a.phoenix_key}"} if self.a.phoenix_key else {}
        provider.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter(endpoint=f"{self.a.phoenix}/v1/traces", headers=key_header)))
        tracer = provider.get_tracer("axqa-real")
        for n in range(8):
            with tracer.start_as_current_span("llm-call") as span:
                span.set_attribute("openinference.span.kind", "LLM")
                span.set_attribute("llm.token_count.total", 100 + n)
                span.set_attribute("llm.token_count.prompt", 70)
                span.set_attribute("llm.token_count.completion", 30 + n)
                time.sleep(0.05 * (n + 1))
                if n == 7:
                    span.set_status(Status(StatusCode.ERROR, "timeout"))
        provider.force_flush()
        i = self.integ("PHOENIX", endpoint=self.a.phoenix, config={"phoenix_project": "axqa-real", "collect_hours": 1})
        if self.a.phoenix_key:  # 인증 사용 Phoenix: 키 없이는 연결 실패로 판정돼야 한다
            r = self.c.post(f"/integrations/{i['id']}/test-connection")
            assert r["status"] == "ERROR", r
            self.c.call("PUT", f"/integrations/{i['id']}", {"secret": self.a.phoenix_key})
        self.connect(i)

        def collected():
            j = self.job(self.c.post(f"/integrations/{i['id']}/collect", {}))
            return j if (j["result"].get("summary") or {}).get("spans", 0) >= 8 else None
        j = wait_until(collected, 120, 5, "Phoenix span 적재")
        err = self.measurements("AI_ERROR_RATE")[0]["value"]
        p95 = self.measurements("AI_LATENCY_P95_MS")[0]["value"]
        assert round(err, 1) == 12.5, err
        assert p95 >= 300, p95
        return f"span {j['result']['summary']['spans']}, 오류율 {err}%, P95 {p95:.0f}ms"

    def smtp_invite(self):
        self.c.put("/system/smtp", {"enabled": True, "host": "127.0.0.1", "port": self.a.smtp_port, "security": "none",
                                    "from_addr": "axqa@ci.local", "public_base_url": self.a.base})
        r = self.c.post("/system/smtp/test", {"to": "ops@ci.local"})
        assert r["ok"], r
        u = self.c.post("/users", {"username": "mail-user", "display_name": "메일 사용자", "email": "mail-user@ci.local",
                                   "platform_roles": [], "invite": True})
        assert u["invite_sent"], u

        def invite_mail():
            box = http_json(f"{self.a.mailpit}/api/v1/search?query=" + urllib.parse.quote("to:mail-user@ci.local"))
            return box["messages"][0] if box.get("messages") else None
        msg = wait_until(invite_mail, 60, 2, "초대 메일 도착(워커 발송)")
        full = http_json(f"{self.a.mailpit}/api/v1/message/{msg['ID']}")
        token = full["Text"].split("/#/invite/")[1].split()[0]
        c2 = Client(self.a.base)
        me = c2.post("/auth/accept-invite", {"token": token, "new_password": "Mail!User2026"})
        assert me["username"] == "mail-user"
        return f"테스트 메일·초대 메일 수신(mailpit), 초대 수락 → 로그인 {me['username']}"

    def webhook(self):
        """프로젝트 Webhook: 로컬 수신 서버로 실제 HTTP 발송·HMAC 서명을 확인한다(메신저 Incoming Webhook 대용)."""
        import hashlib
        import hmac
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        got = []

        class Hook(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                got.append((body, self.headers.get("X-AXQA-Signature")))
                self.send_response(200)
                self.end_headers()
        srv = HTTPServer(("127.0.0.1", 0), Hook)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            self.c.put(f"/projects/{self.pid}", {"settings": {"webhook_url": f"http://127.0.0.1:{srv.server_port}/hook",
                                                              "webhook_events": ["DEFECT_CRITICAL"], "webhook_secret": "ci-hook-secret"}})
            self.c.post(f"/projects/{self.pid}/defects", {"title": "실도구 치명 결함", "severity": "CRITICAL"})
            wait_until(lambda: got, 60, 1, "Webhook 수신")
            body, sig = got[0]
            expected = "sha256=" + hmac.new(b"ci-hook-secret", body, hashlib.sha256).hexdigest()
            payload = json.loads(body)
            assert sig == expected, (sig, expected)
            assert payload["event_type"] == "DEFECT_CRITICAL" and "실도구 치명 결함" in payload["text"], payload
            row = wait_until(lambda: next((o for o in self.c.get("/system/outbox") if o["channel"] == "WEBHOOK" and o["status"] == "SENT"), None),
                             30, 1, "발송 이력 SENT")
            return f"수신·서명 검증 성공, 발송 이력 #{row['id']} SENT"
        finally:
            srv.shutdown()

    def ldap(self):
        import ldap3
        server = ldap3.Server(self.a.ldap)
        conn = ldap3.Connection(server, "cn=admin,dc=example,dc=org", "adminpw", auto_bind=True)
        conn.add("ou=people,dc=example,dc=org", "organizationalUnit")
        conn.add("uid=hong,ou=people,dc=example,dc=org", ["inetOrgPerson"],
                 {"cn": "홍길동", "sn": "홍", "mail": "hong@ci.local", "userPassword": "Ldap!Pass2026"})
        assert conn.result["description"] in ("success", "entryAlreadyExists"), conn.result
        self.c.put("/system/ldap", {"enabled": True, "server_url": self.a.ldap, "bind_dn": "cn=admin,dc=example,dc=org",
                                    "bind_password": "adminpw", "user_base_dn": "ou=people,dc=example,dc=org",
                                    "user_filter": "(uid={username})", "default_platform_roles": ["QA_ENGINEER"]})
        t = self.c.post("/system/ldap/test")
        assert t["ok"], t
        c2 = Client(self.a.base)
        try:
            c2.post("/auth/login", {"username": "hong", "password": "wrong"})
            raise AssertionError("잘못된 LDAP 비밀번호로 로그인됨")
        except ApiError as exc:
            assert exc.status == 401
        me = c2.post("/auth/login", {"username": "hong", "password": "Ldap!Pass2026"})
        assert me["auth_source"] == "LDAP" and me["display_name"] == "홍길동" and me["platform_roles"] == ["QA_ENGINEER"], me
        return f"{t['message']} → hong 로그인, 계정 자동 생성(LDAP, QA_ENGINEER)"

    def ollama(self):
        self.c.put("/system/llm", {"enabled": True, "provider": "ollama", "base_url": self.a.ollama, "model": self.a.ollama_model,
                                   "internal": True, "timeout_sec": 600, "max_requests_per_minute": 0})
        t = self.c.post("/system/llm/test")
        assert t["ok"], t
        self.c.put(f"/projects/{self.pid}", {"settings": {"copilot_enabled": True}})
        s = self.c.post("/copilot/risk-review", {"project_id": self.pid})
        assert s["status"] == "PROPOSED", s
        assert s["tokens_in"], s
        usage = self.c.get("/system/llm/usage")
        return f"{t['message']}, 위험 점검 제안 #{s['id']}(토큰 {s['tokens_in']}/{s['tokens_out']}), 사용량 {usage[0]['calls']}건"

    def builtin_trace(self):
        """LangSmith 대체: tools/axqa_trace.py SDK → 프로젝트 API 토큰으로 실제 HTTP 전송 → 트리·요약 지표."""
        import importlib.util
        tok = self.c.post(f"/projects/{self.pid}/api-tokens", {"name": "trace-sdk", "expires_days": 1})["token"]
        spec = importlib.util.spec_from_file_location("axqa_trace", ROOT / "tools" / "axqa_trace.py")
        sdk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sdk)
        tracer = sdk.Tracer(self.a.base, token=tok, project_id=self.pid, flush_interval=0.2)

        @tracer.traceable(run_type="retriever")
        def search(q):
            return ["doc-1"]

        @tracer.traceable(run_type="llm")
        def answer(q, docs):
            tracer.set_usage(prompt_tokens=40, completion_tokens=8, model="local")
            if q == "boom":
                raise RuntimeError("timeout")
            return "ok"

        @tracer.traceable(name="pipeline")
        def pipeline(q):
            return answer(q, search(q))
        for q in ("a", "b", "boom"):
            try:
                pipeline(q)
            except RuntimeError:
                pass
        tracer.close()
        assert tracer.sent == 9 and tracer.dropped == 0, (tracer.sent, tracer.dropped)
        rows = self.c.get(f"/projects/{self.pid}/traces")
        assert len(rows) == 3 and sum(r["status"] == "ERROR" for r in rows) == 1, rows
        s = self.c.post(f"/projects/{self.pid}/traces/summarize", {"hours": 1})
        ms = {m["metric_code"]: m["value"] for m in s["measurements"]}
        assert round(ms["AI_ERROR_RATE"], 2) == round(200 / 9, 2)  # 예외가 난 llm run 과 이를 감싼 pipeline run and ms["AI_TOKENS_PER_QUERY"] == 48, ms
        return f"SDK → 토큰 인증 전송 {tracer.sent} run, 트레이스 3건(오류 1), 지표 {sorted(ms)}"

    def design_checklists(self):
        """화면 HTML 스캔 → 단위 체크리스트, 업무 흐름 → 통합 체크리스트, 엑셀 산출물 다운로드."""
        html_src = (ROOT / "tests" / "integration_real" / "workspaces" / "signup.html").read_text(encoding="utf-8")
        scan = self.c.post(f"/projects/{self.pid}/ui-screens/scan", {"html": html_src})
        scr = self.c.post(f"/projects/{self.pid}/ui-screens", {"name": "회원 가입", "elements": scan["elements"]})
        unit = self.c.post(f"/ui-screens/{scr['id']}/checklists")
        flow = self.c.post(f"/projects/{self.pid}/business-flows", {"name": "가입 승인", "diagram": {
            "lanes": [{"id": "A", "name": "신청자"}, {"id": "B", "name": "관리자"}],
            "nodes": [{"id": "s", "type": "START", "lane": "A"}, {"id": "t", "type": "SCREEN", "label": "가입 신청", "lane": "A", "screen_id": scr["id"]},
                      {"id": "d", "type": "DECISION", "label": "검토", "lane": "B"}, {"id": "e1", "type": "END", "label": "가입 완료", "lane": "B"},
                      {"id": "e2", "type": "END", "label": "반려", "lane": "B"}],
            "edges": [{"from": "s", "to": "t"}, {"from": "t", "to": "d"}, {"from": "d", "to": "e1", "label": "승인"}, {"from": "d", "to": "e2", "label": "반려"}]}})
        integ = self.c.post(f"/business-flows/{flow['id']}/checklists")
        sizes = []
        for path in (f"/checklists/{unit['id']}/export", f"/checklists/{integ['id']}/export", f"/projects/{self.pid}/ui-screens/export",
                     f"/projects/{self.pid}/business-flows/export"):
            data = self.c.get(path, raw=True)
            assert data[:2] == b"PK", path
            sizes.append(len(data))
        return f"단위 {unit['stats']['total']}항목 · 통합 {integ['stats']['total']}항목, 엑셀 산출물 4종 {sizes}"

    def mfa(self):
        setup = self.c.post("/auth/mfa/setup")
        self.c.post("/auth/mfa/enable", {"code": totp.now_code(setup["secret"])})
        c2 = Client(self.a.base)
        r = c2.post("/auth/login", {"username": "admin", "password": NEW_PW})
        assert r == {"mfa_required": True}, r
        me = c2.post("/auth/mfa/verify", {"code": totp.now_code(setup["secret"], time.time() + 30)})
        assert me["username"] == "admin"
        return "OTP 등록 → 2단계 로그인 성공"

    def final_score(self):
        d = self.c.get(f"/projects/{self.pid}/dashboard")
        s = d["score"]
        measured = [m["metric_code"] for m in s["metrics"] if m["value"] is not None]
        rep = self.c.post(f"/projects/{self.pid}/reports", {"report_type": "PROJECT_SUMMARY", "format": "DOCX"})
        wait_until(lambda: self.c.get(f"/reports/{rep['id']}")["status"] == "SUCCEEDED", 120, 2, "보고서 생성")
        data = self.c.get(f"/reports/{rep['id']}/download", raw=True)
        assert data[:2] == b"PK"
        v = self.c.get("/audit-logs/verify")
        assert v["valid"], v
        return f"종합 {s['total_score']}점·게이트 {s['gate_status']}, 측정 지표 {len(measured)}개, DOCX {len(data)}B, 감사 체인 {v['checked']}건 정상"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--admin-password", required=True)
    ap.add_argument("--workspaces", required=True)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--sonar")
    ap.add_argument("--sonar-password", default="admin")
    ap.add_argument("--zap")
    ap.add_argument("--phoenix")
    ap.add_argument("--phoenix-key", help="인증 사용 Phoenix 의 API 키(또는 PHOENIX_ADMIN_SECRET)")
    ap.add_argument("--mailpit")
    ap.add_argument("--smtp-port", type=int, default=1025)
    ap.add_argument("--ldap")
    ap.add_argument("--ollama")
    ap.add_argument("--ollama-model", default="qwen2.5:0.5b")
    ap.add_argument("--skip", default="", help="쉼표로 구분한 단계 이름(건너뛰기)")
    ap.add_argument("--report", default="integration-real-report.json")
    a = ap.parse_args()
    s = Suite(a)
    s.step("AX-QA 기동·관리자·AX 프로젝트(템플릿)", s.bootstrap)
    if s.pid is None:
        print("기동 실패로 중단")
        return 1
    skip = {x.strip() for x in a.skip.split(",") if x.strip()}
    plan = [
        ("k6", "k6 실행(실제 CLI) → 성능 지표", s.k6, True),
        ("promptfoo", "promptfoo eval(echo) → AI 평가", s.promptfoo, True),
        ("deepeval", "DeepEval test run(사용자 정의 지표) → AI 평가", s.deepeval, True),
        ("gx", "Great Expectations 검증 → 데이터 품질", s.gx, True),
        ("sonarqube", "SonarQube 분석·API 수집 → 코드 품질", s.sonarqube, bool(a.sonar)),
        ("zap", "OWASP ZAP spider·passive → 보안 발견사항", s.zap, bool(a.zap)),
        ("phoenix", "Phoenix OTLP span 적재 → span 수집·AI 운영 지표", s.phoenix, bool(a.phoenix)),
        ("smtp", "SMTP(mailpit) 테스트 메일·초대 메일·초대 수락", s.smtp_invite, bool(a.mailpit)),
        ("webhook", "프로젝트 Webhook 발송", s.webhook, bool(a.mailpit)),
        ("ldap", "OpenLDAP 디렉터리 로그인", s.ldap, bool(a.ldap)),
        ("ollama", "Ollama 로컬 LLM → Copilot 위험 점검·사용량", s.ollama, bool(a.ollama)),
        ("trace", "내장 트레이스 SDK(LangSmith 대체) → 수집·지표", s.builtin_trace, True),
        ("design", "화면 스캔·업무 흐름 → 단위/통합 체크리스트·엑셀 산출물", s.design_checklists, True),
        ("mfa", "관리자 OTP 2단계 인증", s.mfa, True),
        ("final", "종합 점수·DOCX 보고서·감사 무결성", s.final_score, True),
    ]
    for key, name, fn, needs in plan:
        s.step(name, fn, needs and key not in skip)
    print("\n==== 실제 도구 통합 테스트 요약 ====")
    for r in s.results:
        print(f"{r['status']:5} {r['step']}  {r.get('sec', '')}s  {r['detail'][:160]}")
    Path(a.report).write_text(json.dumps(s.results, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = [r for r in s.results if r["status"] == "FAIL"]
    print(f"\nPASS {sum(r['status'] == 'PASS' for r in s.results)} · FAIL {len(failed)} · SKIP {sum(r['status'] == 'SKIP' for r in s.results)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
