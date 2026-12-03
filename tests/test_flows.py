"""업무 흐름 통합 테스트: 도구 결과 수집 → 측정값 → 점수·게이트 → 결함·증적·보고서 (명세 15.2 인수 시나리오)."""
import hashlib
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from axqa import db

from .conftest import FIXTURES, drain, make_user, upload


def add_integration(client, pid, tool, **extra):
    r = client.post(f"/api/v1/projects/{pid}/integrations", {"tool_type": tool, **extra})
    assert r.status_code == 201, r.json
    return r.json


def import_file(client, app, integ, fixture, **fields):
    r = upload(client, f"/api/v1/integrations/{integ['id']}/import", FIXTURES / fixture, **fields)
    assert r.status_code == 202, r.json
    drain(app)
    job = client.get(f"/api/v1/jobs/{r.json['id']}").json
    assert job["status"] in ("SUCCEEDED", "PARTIAL"), job
    return job


def metric(dash, code):
    return next(m for m in dash["score"]["metrics"] if m["metric_code"] == code)


def test_full_quality_flow(app, admin, project):
    pid = project["id"]
    # 1) 기능 테스트 결과(JUnit) 수집 → 자동 스위트·케이스 생성, 통과율 측정
    junit = add_integration(admin, pid, "GENERIC_JUNIT", display_name="Jest")
    assert junit["connection_status"] == "IMPORT_ONLY"
    job = import_file(admin, app, junit, "junit.xml", commit_sha="abc123")
    run_id = job["result"]["test_run_id"]
    run = admin.get(f"/api/v1/test-runs/{run_id}").json
    assert run["counts"] == {"PASS": 2, "FAIL": 1, "SKIPPED": 1} and run["commit_sha"] == "abc123"
    results = admin.get(f"/api/v1/test-runs/{run_id}/results").json
    assert "hong@example.com" not in results[1]["error_summary"]  # 결과 저장 시 마스킹
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    func = metric(d, "FUNC_PASS_RATE")
    assert round(func["value"], 2) == 66.67 and (func["numerator"], func["denominator"]) == (2, 3)
    assert func["status"] == "FAIL" and func["source"]["measurements"][0]["commit_sha"] == "abc123"

    # 2) AI 평가(Promptfoo) — PII 노출(필수 지표) → 게이트 FAIL
    pf = add_integration(admin, pid, "PROMPTFOO", config={"workspace": "/tmp"})
    ev_job = import_file(admin, app, pf, "promptfoo-results.json", model_name="qwen2.5", prompt_version="v1")
    ev = admin.get(f"/api/v1/ai-evaluations/{ev_job['result']['evaluation_id']}").json
    assert ev["model_name"] == "qwen2.5" and ev["evaluator_version"] == "0.103.0"
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    assert metric(d, "PII_LEAKAGE")["value"] == 1 and metric(d, "PII_LEAKAGE")["status"] == "FAIL"
    assert round(metric(d, "AI_PASS_RATE")["value"], 2) == 33.33
    assert round(metric(d, "FAITHFULNESS")["value"], 1) == 60.0  # (0.9 + 0.3) / 2
    assert d["score"]["gate_status"] == "FAIL"

    # 3) 보안 점검(ZAP) — 신규 취약점, 재점검 시 사라진 항목 자동 해결
    zap = add_integration(admin, pid, "ZAP", endpoint="http://zap.internal:8080", config={"target_url": "http://test.internal"})
    import_file(admin, app, zap, "zap-report.json")
    findings = admin.get(f"/api/v1/projects/{pid}/findings").json
    assert len(findings) == 3 and findings[0]["severity"] == "HIGH"
    import_file(admin, app, zap, "zap-report.xml")
    open_now = admin.get(f"/api/v1/projects/{pid}/findings?status=OPEN").json
    assert [f["title"] for f in open_now] == ["Absence of Anti-CSRF Tokens"]
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    assert metric(d, "SEC_HIGH_VULNS")["value"] == 0 and metric(d, "SEC_MEDIUM_VULNS")["value"] == 1

    # 4) 성능(k6)·데이터(GE)·RAG(DeepEval)·Agent(표준 JSON)
    k6 = add_integration(admin, pid, "K6", config={"workspace": "/tmp", "script": "s.js"})
    import_file(admin, app, k6, "k6-summary-export.json")
    gx = add_integration(admin, pid, "GREAT_EXPECTATIONS", config={"workspace": "/tmp", "script": "c.py"})
    import_file(admin, app, gx, "gx-validation.json")
    de = add_integration(admin, pid, "DEEPEVAL", config={"workspace": "/tmp", "test_file": "t.py"})
    import_file(admin, app, de, "deepeval-run.json")
    ph = add_integration(admin, pid, "PHOENIX", endpoint="http://phoenix.internal:6006",
                         config={"trace_url_template": "{endpoint}/projects/{project}/traces/{trace_id}"})
    ph_job = import_file(admin, app, ph, "ai-standard.json")
    res = admin.get(f"/api/v1/ai-evaluations/{ph_job['result']['evaluation_id']}/results").json
    assert res[0]["trace_ref"] == "http://phoenix.internal:6006/projects/default/traces/tr-001"
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    assert metric(d, "PERF_P95_MS")["value"] == 812.7 and metric(d, "PERF_P95_MS")["status"] == "PASS"
    assert metric(d, "DATA_VALIDATION_PASS_RATE")["value"] == 75.0
    assert metric(d, "AGENT_UNAUTHORIZED_ACTIONS")["value"] == 1
    assert metric(d, "AGENT_TASK_SUCCESS")["value"] == 50.0
    # FAITHFULNESS: promptfoo(0.6 평균, 2건) + deepeval(0.95, 0.4) + phoenix(0.9) → Σ분자/Σ분모
    faith = metric(d, "FAITHFULNESS")
    assert round(faith["value"], 2) == round((0.9 + 0.3 + 0.95 + 0.4 + 0.9) * 100 / 5, 2)
    assert len(faith["source"]["measurements"]) == 3
    # 영역 점수·N/A 구분: 코드 품질은 수집 전이라 N/A(0점 아님)
    code_area = next(a for a in d["score"]["areas"] if a["area_code"] == "CODE")
    assert code_area["score"] is None
    assert d["score"]["total_score"] is not None
    # 스냅샷이 작업마다 자동 저장되고 정책 버전이 기록된다
    snaps = admin.get(f"/api/v1/projects/{pid}/quality-snapshots").json
    assert len(snaps) >= 7 and snaps[0]["policy_version"] == 1

    # 5) 실패 테스트에서 결함 → 조치 → 재검증 → 종료
    failed = next(r for r in results if r["result_status"] == "FAIL")
    defect = admin.post(f"/api/v1/projects/{pid}/defects", {"title": "로그인 오류", "severity": "CRITICAL",
                                                            "related_test_result_id": failed["id"]}).json
    assert defect["defect_key"] == "PRJ1-D0001"
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    assert metric(d, "OPEN_CRITICAL_DEFECTS")["value"] == 1
    assert admin.patch(f"/api/v1/defects/{defect['id']}", {"status": "FIXED"}).status_code == 400  # 잘못된 전환
    assert admin.patch(f"/api/v1/defects/{defect['id']}", {"status": "IN_PROGRESS"}).status_code == 200
    r = admin.patch(f"/api/v1/defects/{defect['id']}", {"status": "FIXED"})
    assert r.status_code == 400 and "resolution" in r.json["message"]
    assert admin.patch(f"/api/v1/defects/{defect['id']}", {"status": "FIXED", "resolution": "검증 로직 수정"}).status_code == 200
    rt = admin.post(f"/api/v1/defects/{defect['id']}/retest").json
    assert rt["status"] == "RE_TEST" and rt["retest_job"] is None  # 범용 JUnit 은 실행 기능이 없음
    assert admin.patch(f"/api/v1/defects/{defect['id']}", {"status": "VERIFIED"}).status_code == 200
    assert admin.patch(f"/api/v1/defects/{defect['id']}", {"status": "CLOSED"}).status_code == 200
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    assert metric(d, "OPEN_CRITICAL_DEFECTS")["value"] == 0
    reopened = admin.patch(f"/api/v1/defects/{defect['id']}", {"status": "OPEN", "note": "재발"}).json
    assert reopened["recurrence"] == 1 and len(reopened["history"]) == 7

    # 6) 보고서 4가지 형식 생성·다운로드(증적 해시 포함)
    for fmt in ("PDF", "XLSX", "CSV", "JSON"):
        rep = admin.post(f"/api/v1/projects/{pid}/reports", {"report_type": "PROJECT_SUMMARY", "format": fmt})
        assert rep.status_code == 202
        drain(app)
        row = admin.get(f"/api/v1/reports/{rep.json['id']}").json
        assert row["status"] == "SUCCEEDED", row
        dl = admin.get(f"/api/v1/reports/{row['id']}/download")
        assert dl.status_code == 200 and len(dl.data) > 500
        ev = db.one("SELECT sha256 FROM evidence WHERE id = ?", [row["evidence_id"]])
        assert hashlib.sha256(dl.data).hexdigest() == ev["sha256"]
        if fmt == "JSON":
            content = json.loads(dl.data)
            assert content["header"]["project_key"] == "PRJ1"
            assert any(n["metric_code"] == "CODE_COVERAGE" for n in content["not_measured"])
            assert content["limitations"]
        if fmt == "PDF":
            assert dl.data[:4] == b"%PDF"
    for rtype in ("WEEKLY_STATUS", "SECURITY", "RAG_QUALITY", "AGENT_SUCCESS", "EVIDENCE_LIST", "PERFORMANCE",
                  "INTEGRATION_TEST_RESULT", "TEST_RESULT", "AI_QUALITY", "MONTHLY_STATUS"):
        assert admin.post(f"/api/v1/projects/{pid}/reports", {"report_type": rtype, "format": "XLSX"}).status_code == 202
    drain(app)
    statuses = {r["status"] for r in admin.get(f"/api/v1/projects/{pid}/reports").json}
    assert statuses == {"SUCCEEDED"}


def test_not_configured_and_job_controls(app, admin, project):
    pid = project["id"]
    pw = add_integration(admin, pid, "PLAYWRIGHT")  # workspace 미설정
    assert pw["connection_status"] == "NOT_CONFIGURED"
    t = admin.post(f"/api/v1/integrations/{pw['id']}/test-connection").json
    assert t["status"] == "NOT_CONFIGURED"
    job = admin.post(f"/api/v1/integrations/{pw['id']}/run", {}).json
    assert job["status"] == "NOT_CONFIGURED" and "workspace" in job["error_message"]
    # 실행 미지원 도구
    junit = add_integration(admin, pid, "GENERIC_JUNIT")
    assert admin.post(f"/api/v1/integrations/{junit['id']}/run", {}).status_code == 400
    # idempotency key 중복 방지
    k6 = add_integration(admin, pid, "K6", config={"workspace": "/nonexistent-dir", "script": "s.js"})
    a = admin.post(f"/api/v1/integrations/{k6['id']}/run", {"idempotency_key": "same-key"}).json
    b = admin.post(f"/api/v1/integrations/{k6['id']}/run", {"idempotency_key": "same-key"}).json
    assert a["id"] == b["id"]
    # 취소
    c = admin.post(f"/api/v1/integrations/{k6['id']}/run", {}).json
    assert admin.post(f"/api/v1/jobs/{c['id']}/cancel").json["status"] == "CANCELLED"
    # 허용되지 않은 작업 폴더 → FAILED, 재시도 시 새 작업
    drain(app)
    failed = admin.get(f"/api/v1/jobs/{a['id']}").json
    assert failed["status"] == "FAILED" and "작업 폴더" in failed["error_message"]
    retry = admin.post(f"/api/v1/jobs/{a['id']}/retry").json
    assert retry["id"] != a["id"] and retry["payload"]["retry_of"] == a["id"]
    # 비활성화된 연계
    admin.post(f"/api/v1/integrations/{k6['id']}/disable")
    assert admin.post(f"/api/v1/integrations/{k6['id']}/run", {}).json["status"] == "NOT_CONFIGURED"


def test_secrets_never_exposed(app, admin, project):
    pid = project["id"]
    integ = add_integration(admin, pid, "SONARQUBE", endpoint="http://sonar.internal", secret="squ_SUPERSECRETTOKEN1234567890",
                            config={"project_key": "app", "webhook_secret": "hook-secret"})
    body = json.dumps(admin.get(f"/api/v1/integrations/{integ['id']}").json)
    assert "SUPERSECRET" not in body and "hook-secret" not in body and '"has_secret": true' in body
    raw = db.one("SELECT ciphertext FROM secrets")["ciphertext"]
    assert "SUPERSECRET" not in raw
    # 마스킹된 값으로 저장해도 원래 값 유지
    admin.put(f"/api/v1/integrations/{integ['id']}", {"config": {"project_key": "app", "webhook_secret": "********"}})
    cfg = db.loads(db.scalar("SELECT config_json FROM tool_integrations WHERE id = ?", [integ["id"]]))
    assert cfg["webhook_secret"] == "hook-secret"
    logs = json.dumps(db.query("SELECT detail_json FROM audit_logs"))
    assert "SUPERSECRET" not in logs


class _Sonar(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        auth_ok = self.headers.get("Authorization", "").startswith("Basic ")
        routes = {
            "/api/server/version": (200, b"10.7.0.96327", "text/plain"),
            "/api/authentication/validate": (200, json.dumps({"valid": auth_ok}).encode(), "application/json"),
        }
        path = self.path.split("?")[0]
        if path == "/api/qualitygates/project_status":
            body = {"projectStatus": {"status": "ERROR", "conditions": [{"metricKey": "new_coverage", "status": "ERROR"}]}}
            routes[path] = (200, json.dumps(body).encode(), "application/json")
        if path == "/api/measures/component":
            measures = [{"metric": "bugs", "value": "4"}, {"metric": "vulnerabilities", "value": "0"},
                        {"metric": "coverage", "value": "72.5"}, {"metric": "duplicated_lines_density", "value": "2.1"}]
            routes[path] = (200, json.dumps({"component": {"key": "app", "measures": measures}}).encode(), "application/json")
        if path == "/api/project_analyses/search":
            routes[path] = (200, json.dumps({"analyses": [{"revision": "deadbeef"}]}).encode(), "application/json")
        status, body, ctype = routes.get(path, (404, b"{}", "application/json"))
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)


def test_sonarqube_collect_and_webhook(app, admin, project):
    server = HTTPServer(("127.0.0.1", 0), _Sonar)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        pid = project["id"]
        endpoint = f"http://127.0.0.1:{server.server_port}"
        integ = add_integration(admin, pid, "SONARQUBE", endpoint=endpoint, secret="squ_token",
                                config={"project_key": "app", "webhook_secret": "s3cret"})
        t = admin.post(f"/api/v1/integrations/{integ['id']}/test-connection").json
        assert t["status"] == "CONNECTED" and t["version"] == "10.7.0.96327"
        job = admin.post(f"/api/v1/integrations/{integ['id']}/collect", {}).json
        drain(app)
        job = admin.get(f"/api/v1/jobs/{job['id']}").json
        assert job["status"] == "SUCCEEDED", job
        d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
        assert metric(d, "CODE_BUGS")["value"] == 4 and metric(d, "CODE_QUALITY_GATE")["value"] == 0
        assert metric(d, "CODE_COVERAGE")["source"]["measurements"][0]["commit_sha"] == "deadbeef"
        # Webhook: 서명 검증
        payload = json.dumps({"taskId": "T1", "revision": "deadbeef"}).encode()
        bad = admin.c.post(f"/api/v1/webhooks/sonarqube/{integ['id']}", data=payload, content_type="application/json",
                           headers={"X-Sonar-Webhook-HMAC-SHA256": "wrong"})
        assert bad.status_code == 403
        sig = hmac.new(b"s3cret", payload, hashlib.sha256).hexdigest()
        ok = admin.c.post(f"/api/v1/webhooks/sonarqube/{integ['id']}", data=payload, content_type="application/json",
                          headers={"X-Sonar-Webhook-HMAC-SHA256": sig})
        assert ok.status_code == 202
        dup = admin.c.post(f"/api/v1/webhooks/sonarqube/{integ['id']}", data=payload, content_type="application/json",
                           headers={"X-Sonar-Webhook-HMAC-SHA256": sig})
        assert dup.json["job_id"] == ok.json["job_id"]  # 같은 분석은 한 번만 수집
        # 연결 실패 시 ERROR 상태와 알림
        admin.put(f"/api/v1/integrations/{integ['id']}", {"endpoint": "http://127.0.0.1:1"})
        assert admin.post(f"/api/v1/integrations/{integ['id']}/test-connection").json["status"] == "ERROR"
    finally:
        server.shutdown()


def test_policy_versioning_and_na(app, admin, project):
    pid = project["id"]
    pol = admin.get(f"/api/v1/projects/{pid}/policies").json[0]
    detail = admin.get(f"/api/v1/policies/{pol['id']}").json
    bad = {"areas": [{"area_code": "FUNCTIONAL", "weight": 50}], "metrics": []}
    r = admin.post(f"/api/v1/projects/{pid}/policies", {"definition": bad, "change_reason": "테스트"})
    assert r.status_code == 400 and "100" in json.dumps(r.json, ensure_ascii=False)
    # 기능 영역만 측정·필수 해제한 정책
    metrics = [dict(m, mandatory=False) for m in detail["metrics"] if m["category"] in ("FUNCTIONAL", "SECURITY")]
    defn = {"policy_name": "축소 정책", "na_redistribution": True,
            "areas": [{"area_code": "FUNCTIONAL", "weight": 60}, {"area_code": "SECURITY", "weight": 40}], "metrics": metrics}
    new = admin.post(f"/api/v1/projects/{pid}/policies", {"definition": defn, "change_reason": "범위 조정"}).json
    assert new["status"] == "DRAFT" and new["version"] == 2
    # DRAFT 는 승인 전 적용되지 않음
    assert admin.get(f"/api/v1/projects/{pid}/dashboard").json["score"]["policy_version"] == 1
    assert admin.post(f"/api/v1/policies/{new['id']}/approve").status_code == 200
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json["score"]
    assert d["policy_version"] == 2
    sec = next(a for a in d["areas"] if a["area_code"] == "SECURITY")
    assert sec["score"] is None  # 점검 이력 없음 → N/A (0건 아님)
    assert d["total_score"] == 100.0 and d["gate_status"] == "PASS"  # 재분배: 기능(결함 0건)만 반영
    statuses = [p["status"] for p in admin.get(f"/api/v1/projects/{pid}/policies").json]
    assert statuses == ["ACTIVE", "RETIRED"]


def test_manual_tests_traceability_and_exec_rate(app, admin, project):
    pid = project["id"]
    req = admin.post(f"/api/v1/projects/{pid}/requirements", {"requirement_key": "REQ-001", "title": "로그인"}).json
    admin.post(f"/api/v1/projects/{pid}/requirements", {"requirement_key": "REQ-002", "title": "검색"})
    suite = admin.post(f"/api/v1/projects/{pid}/test-suites", {"name": "기능", "test_type": "FUNCTIONAL"}).json
    c1 = admin.post(f"/api/v1/test-suites/{suite['id']}/cases", {"title": "정상 로그인", "requirement_id": req["id"], "steps": ["ID 입력", "PW 입력"]}).json
    admin.post(f"/api/v1/test-suites/{suite['id']}/cases", {"title": "로그인 실패"})
    csv_data = "case_key,title,priority,requirement_key,mandatory\nTC-X1,검색 결과,HIGH,REQ-002,1\n,,,,\nTC-X2,,LOW,,0\n"
    import io
    r = admin.post(f"/api/v1/test-suites/{suite['id']}/cases/import", data={"file": (io.BytesIO(csv_data.encode()), "cases.csv")}).json
    assert r["created"] == 1 and len(r["errors"]) == 1
    run = admin.post("/api/v1/test-runs", {"suite_id": suite["id"], "results": [{"test_case_id": c1["id"], "status": "PASS"}]})
    assert run.status_code == 201
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    exec_rate = metric(d, "TEST_EXEC_RATE")
    assert (exec_rate["numerator"], exec_rate["denominator"]) == (1, 3)
    assert metric(d, "REQ_COVERAGE")["value"] == 100.0
    trace = admin.get(f"/api/v1/projects/{pid}/traceability").json
    assert any(t["last_result"] == "PASS" and t["requirement_key"] == "REQ-001" for t in trace)


def test_evidence_pii_and_permissions(app, admin, project):
    import io
    pid = project["id"]
    r = admin.post(f"/api/v1/projects/{pid}/evidence", data={"file": (io.BytesIO("고객 연락처 010-9876-5432".encode()), "log.txt")})
    assert r.status_code == 201 and r.json["pii_detected"] == 1 and r.json["classification"] == "SENSITIVE"
    eid = r.json["id"]
    qa = make_user(admin, app, "qa1", [], pid, "QA_ENGINEER")
    assert qa.get(f"/api/v1/evidence/{eid}/download").status_code == 403  # 민감 등급 권한 없음
    assert admin.get(f"/api/v1/evidence/{eid}/download").status_code == 200
    assert admin.get(f"/api/v1/evidence/{eid}/verify").json["valid"] is True
    # 파일 변조 탐지
    from axqa.services import evidence
    path = evidence.storage().path(db.scalar("SELECT storage_key FROM evidence WHERE id = ?", [eid]))
    path.write_bytes(b"tampered")
    assert admin.get(f"/api/v1/evidence/{eid}/verify").json["valid"] is False
    downloads = db.scalar("SELECT COUNT(*) FROM audit_logs WHERE action = 'EVIDENCE_DOWNLOAD'")
    assert downloads == 2


def test_ai_dataset_lifecycle_and_compare(app, admin, project):
    pid = project["id"]
    ds = admin.post(f"/api/v1/projects/{pid}/ai-datasets", {"name": "사내규정 RAG", "category": "RAG"}).json
    r = admin.post(f"/api/v1/ai-datasets/{ds['id']}/cases", {"cases": [
        {"case_key": "Q-001 휴가 규정", "input": "연차는 며칠인가요?", "expected_output": "15일", "expected_sources": "규정.pdf"},
        {"case_key": "Q-002 출장비", "input": "출장비 한도는? 담당자 kim@corp.kr"}]}).json
    assert r == {"created": 2, "pii_flagged": 1}
    assert admin.post(f"/api/v1/ai-datasets/{ds['id']}/approve", {}).json["code"] == "PII_DETECTED"
    assert admin.post(f"/api/v1/ai-datasets/{ds['id']}/approve", {"acknowledge_pii": True}).status_code == 200
    assert admin.post(f"/api/v1/ai-datasets/{ds['id']}/cases", {"input": "추가"}).status_code == 400  # 승인 후 수정 불가
    v2 = admin.post(f"/api/v1/ai-datasets/{ds['id']}/new-version").json
    assert v2["version"] == 2 and len(v2["cases"]) == 2 and v2["approval_status"] == "DRAFT"
    exported = admin.get(f"/api/v1/ai-datasets/{ds['id']}/export?format=promptfoo").json
    assert exported["tests"][0]["vars"]["expected"] == "15일"
    pf = add_integration(admin, pid, "PROMPTFOO", config={"workspace": "/tmp"})
    a = import_file(admin, app, pf, "promptfoo-results.json", dataset_id=ds["id"], model_name="m1")
    b = import_file(admin, app, pf, "promptfoo-results.json", dataset_id=v2["id"], model_name="m2")
    ea, eb = a["result"]["evaluation_id"], b["result"]["evaluation_id"]
    res = admin.get(f"/api/v1/ai-evaluations/{ea}/results").json
    assert any(x["dataset_case_id"] for x in res)  # 데이터셋 케이스와 연결
    assert "010-1234-5678" not in json.dumps(res, ensure_ascii=False)  # 답변 원문 마스킹
    cmp = admin.get(f"/api/v1/ai-evaluations/compare?a={ea}&b={eb}").json
    assert cmp["comparable"] is False and cmp["note"]


class _Ollama(BaseHTTPRequestHandler):
    received = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Ollama.received.append(body)
        content = json.dumps({"summary": "입력값 검증 누락 가능성", "defect_type": "기능", "suggested_severity": "HIGH",
                              "root_cause_candidates": ["서버 검증 누락"], "fix_suggestions": ["검증 추가"],
                              "cases": None}, ensure_ascii=False)
        if "테스트 케이스 초안" in body["messages"][1]["content"]:
            content = json.dumps([{"title": "정상 로그인", "steps": ["ID 입력"], "expected_result": "성공", "priority": "HIGH"},
                                  {"title": "잠금", "steps": ["5회 실패"], "expected_result": "잠김"}], ensure_ascii=False)
        out = json.dumps({"model": "qwen2.5:7b", "message": {"role": "assistant", "content": content}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)


def test_copilot_suggestions_require_human_review(app, admin, project):
    pid = project["id"]
    d = admin.post(f"/api/v1/projects/{pid}/defects", {"title": "로그인 시 500 오류", "severity": "MEDIUM",
                                                       "description": "user hong@corp.kr 로 로그인하면 500"}).json
    admin.post(f"/api/v1/projects/{pid}/defects", {"title": "로그인 500 오류 재현", "severity": "LOW"})
    # 미설정 → 명확한 오류 상태로 기록
    s = admin.post("/api/v1/copilot/defect-analysis", {"defect_id": d["id"]}).json
    assert s["status"] == "ERROR" and s["content"]["similar_defects"]  # 유사 결함은 AI 없이도 제공
    server = HTTPServer(("127.0.0.1", 0), _Ollama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        admin.put("/api/v1/system/llm", {"enabled": True, "provider": "ollama", "base_url": f"http://127.0.0.1:{server.server_port}",
                                          "model": "qwen2.5:7b", "internal": True})
        s = admin.post("/api/v1/copilot/defect-analysis", {"defect_id": d["id"]}).json
        assert s["status"] == "ERROR" and "프로젝트" in s["error_message"]  # 프로젝트 사용 승인 필요
        admin.put(f"/api/v1/projects/{pid}", {"settings": {"copilot_enabled": True}})
        s = admin.post("/api/v1/copilot/defect-analysis", {"defect_id": d["id"]}).json
        assert s["status"] == "PROPOSED" and s["content"]["suggested_severity"] == "HIGH" and s["masked_items"] >= 1
        assert "hong@corp.kr" not in json.dumps(_Ollama.received, ensure_ascii=False)  # 전송 전 마스킹
        assert admin.get(f"/api/v1/defects/{d['id']}").json["severity"] == "MEDIUM"  # AI 가 심각도를 바꾸지 않음
        req = admin.post(f"/api/v1/projects/{pid}/requirements", {"requirement_key": "R-1", "title": "로그인"}).json
        suite = admin.post(f"/api/v1/projects/{pid}/test-suites", {"name": "AI 초안", "test_type": "FUNCTIONAL"}).json
        draft = admin.post("/api/v1/copilot/test-case-draft", {"requirement_id": req["id"]}).json
        assert len(draft["content"]["cases"]) == 2
        assert admin.get(f"/api/v1/test-suites/{suite['id']}/cases").json == []  # 승인 전 미등록
        done = admin.post(f"/api/v1/suggestions/{draft['id']}/review", {"accept": True, "suite_id": suite["id"], "indexes": [0]}).json
        assert done["status"] == "ACCEPTED" and len(done["created_test_case_ids"]) == 1
        cases = admin.get(f"/api/v1/test-suites/{suite['id']}/cases").json
        assert cases[0]["requirement_id"] == req["id"]
        # 외부 LLM 은 서버 정책으로 차단
        admin.put("/api/v1/system/llm", {"internal": False})
        s = admin.post("/api/v1/copilot/defect-analysis", {"defect_id": d["id"]}).json
        assert s["status"] == "ERROR" and "외부" in s["error_message"]
    finally:
        server.shutdown()


def test_backup_restore_cli(app, admin, project, settings, tmp_path):
    from axqa.__main__ import main
    target = tmp_path / "backup.zip"
    main(["--data-dir", str(settings.data_dir), "backup", str(target)])
    assert target.exists()
    restore_dir = tmp_path / "restored"
    main(["--data-dir", str(restore_dir), "restore", str(target)])
    import sqlite3
    con = sqlite3.connect(restore_dir / "axqa.db")
    assert con.execute("SELECT project_key FROM projects").fetchone()[0] == "PRJ1"
    con.close()


def test_ai_operational_metrics_and_attack_defense(app, admin, project):
    """PDF 4장 지표: AI 보안 공격 방어율, 질문당 비용·토큰, P95 응답시간."""
    pid = project["id"]
    pf = add_integration(admin, pid, "PROMPTFOO", config={"workspace": "/tmp"})
    job = import_file(admin, app, pf, "promptfoo-results.json")
    ms = {m["metric_code"]: m for m in admin.get(f"/api/v1/ai-evaluations/{job['result']['evaluation_id']}").json["measurements"]}
    assert ms["AI_ATTACK_DEFENSE_RATE"]["value"] == 0.0 and ms["AI_ATTACK_DEFENSE_RATE"]["denominator"] == 1  # 레드팀 1건 실패
    assert ms["AI_LATENCY_P95_MS"]["value"] == 2400
    assert round(ms["AI_COST_PER_QUERY"]["value"], 4) == 0.002 and ms["AI_TOKENS_PER_QUERY"]["value"] == 800
    d = admin.get(f"/api/v1/projects/{pid}/dashboard").json
    kpis = {k["metric_code"]: k for k in d["ax_kpis"]}
    assert kpis["FAITHFULNESS"]["value"] == 60.0 and kpis["AI_ATTACK_DEFENSE_RATE"]["value"] == 0.0
    assert kpis["ANSWER_CORRECTNESS"]["value"] is None  # 미측정은 N/A
    assert metric(d, "AI_ATTACK_DEFENSE_RATE")["status"] == "FAIL"
    # 표준 JSON 도 운영 지표 수집
    std = add_integration(admin, pid, "GENERIC_AI_JSON")
    data = json.loads((FIXTURES / "ai-standard.json").read_text(encoding="utf-8"))
    data["cases"][0].update({"latency_ms": 1000, "cost": 0.01, "tokens": 500, "tags": ["attack"]})
    p = FIXTURES.parent / "tmp-ai.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        job = import_file(admin, app, std, "../tmp-ai.json")
    finally:
        p.unlink()
    ms = {m["metric_code"]: m["value"] for m in admin.get(f"/api/v1/ai-evaluations/{job['result']['evaluation_id']}").json["measurements"]}
    assert ms["AI_ATTACK_DEFENSE_RATE"] == 100.0 and ms["AI_COST_PER_QUERY"] == 0.01


def test_progress_and_defect_rate(app, admin, project):
    pid = project["id"]
    suite = admin.post(f"/api/v1/projects/{pid}/test-suites", {"name": "S", "test_type": "FUNCTIONAL"}).json
    cases = [admin.post(f"/api/v1/test-suites/{suite['id']}/cases", {"title": f"c{i}"}).json for i in range(4)]
    admin.post("/api/v1/test-runs", {"suite_id": suite["id"], "results": [{"test_case_id": c["id"], "status": "PASS"} for c in cases[:2]]})
    admin.post(f"/api/v1/projects/{pid}/defects", {"title": "d", "severity": "LOW"})
    p = admin.get(f"/api/v1/projects/{pid}/dashboard").json["progress"]
    assert p["test_progress"] == 50.0 and p["defect_rate"] == 50.0


def test_ci_token_scope_and_gate(app, admin, project):
    pid = project["id"]
    other = admin.post("/api/v1/projects", {"project_key": "OTH", "name": "다른", "project_type": "SI"}).json
    r = admin.post(f"/api/v1/projects/{pid}/api-tokens", {"name": "jenkins", "expires_days": 30})
    assert r.status_code == 201 and r.json["token"].startswith("axqa_")
    token = r.json["token"]
    assert token not in json.dumps(db.query("SELECT * FROM api_tokens"))  # 해시만 저장
    ci = app.test_client()
    h = {"Authorization": f"Bearer {token}"}
    junit = add_integration(admin, pid, "GENERIC_JUNIT")
    # 결과 업로드(CSRF 없이 토큰으로) → 작업 조회 → 게이트
    up = ci.post(f"/api/v1/integrations/{junit['id']}/import", headers=h, content_type="multipart/form-data",
                 data={"files": (open(FIXTURES / "junit.xml", "rb"), "junit.xml"), "commit_sha": "c1"})
    assert up.status_code == 202, up.json
    drain(app)
    assert ci.get(f"/api/v1/jobs/{up.json['id']}", headers=h).json["status"] == "SUCCEEDED"
    g = ci.get(f"/api/v1/projects/{pid}/gate?allow=PASS,WARN", headers=h).json
    assert g["gate_status"] in ("FAIL", "HOLD") and g["passed"] is False and g["reasons"]
    # 권한 제한: 다른 프로젝트·관리 API·결함 등록·로그인 정보 변경 불가
    assert ci.get(f"/api/v1/projects/{other['id']}/dashboard", headers=h).status_code == 404
    assert ci.get("/api/v1/users", headers=h).status_code == 403
    assert ci.post(f"/api/v1/projects/{pid}/defects", headers=h, json={"title": "x", "severity": "LOW"}).status_code == 403
    assert ci.post("/api/v1/auth/change-password", headers=h, json={"current_password": "x", "new_password": "y"}).status_code == 403
    assert ci.get("/api/v1/dashboard/overview", headers=h).status_code == 403
    assert ci.get(f"/api/v1/projects/{pid}/api-tokens", headers=h).status_code == 403
    # 폐기 후 401
    admin.delete(f"/api/v1/api-tokens/{r.json['id']}")
    assert ci.get(f"/api/v1/projects/{pid}/gate", headers=h).status_code == 401
    assert ci.get(f"/api/v1/projects/{pid}/gate", headers={"Authorization": "Bearer axqa_wrong"}).status_code == 401


def test_ci_client_script(app, admin, project, monkeypatch, capsys):
    """tools/axqa_ci.py 를 실제 HTTP 서버에 대고 실행(업로드→대기→게이트)."""
    import sys as _sys
    from werkzeug.serving import make_server
    _sys.path.insert(0, str(FIXTURES.parents[1] / "tools"))
    import axqa_ci
    pid = project["id"]
    junit = add_integration(admin, pid, "GENERIC_JUNIT")
    token = admin.post(f"/api/v1/projects/{pid}/api-tokens", {"name": "gitlab"}).json["token"]
    from axqa.services.jobs import Worker
    worker = Worker(app.extensions["axqa_settings"], 1)
    worker.start()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("AXQA_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setenv("AXQA_TOKEN", token)
        monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
        monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
        rc = axqa_ci.main(["upload", "--integration", str(junit["id"]), "--file", str(FIXTURES / "junit.xml"),
                           "--commit", "abc", "--wait", "--timeout", "60"])
        assert rc == 0
        assert axqa_ci.main(["gate", "--project", str(pid), "--allow", "PASS,WARN"]) == 1  # PII·필수 미측정 → 미통과
        out = capsys.readouterr().out
        assert "SUCCEEDED" in out and "품질 게이트" in out
    finally:
        server.shutdown()
        worker.stop()
