"""도구 결과(IngestResult)를 공통 품질 데이터 모델로 저장한다(명세 1.2-3, 2.1).

모든 도구 결과는 다음 순서로 저장된다.
1) 결과 종류별 업무 테이블(test_runs/test_results, ai_evaluations/results, findings)
2) 점수 계산용 표준 측정값(measurements) — 도구, 버전, 시각, 분자/분모, 산식 포함
원본 결과 파일은 호출자가 evidence(is_raw=1)로 먼저 저장하고 raw_evidence_id 로 넘긴다.
"""
from __future__ import annotations

from .. import db
from ..integrations.base import KIND_AI, KIND_METRICS, KIND_SCAN, KIND_TEST, IngestResult
from ..security.masking import mask_text
from . import catalog, notifications

FUNCTIONAL_SUITE_TYPES = ("FUNCTIONAL", "API", "UI", "INTEGRATION", "REGRESSION")


def _unit(code: str) -> str | None:
    meta = catalog.METRICS.get(code)
    return meta[3] if meta else None


def emit(project_id: int, metric_code: str, value: float, *, group_key: str, source_type: str, source_id=None,
         numerator=None, denominator=None, formula=None, integration: dict | None = None, tool_version=None,
         environment_id=None, commit_sha=None, dataset_version=None) -> int:
    return db.insert("measurements", {
        "project_id": project_id, "metric_code": metric_code, "value": float(value), "numerator": numerator,
        "denominator": denominator, "unit": _unit(metric_code),
        "formula": formula or (catalog.METRICS.get(metric_code, [None] * 5)[4]),
        "tool_type": integration["tool_type"] if integration else "PLATFORM", "tool_version": tool_version,
        "tool_integration_id": integration["id"] if integration else None, "source_type": source_type,
        "source_id": source_id, "group_key": group_key, "dataset_version": dataset_version,
        "environment_id": environment_id, "commit_sha": commit_sha, "measured_at": db.utcnow(),
    })


def persist(project_id: int, integration: dict, result: IngestResult, *, job: dict | None = None,
            raw_evidence_id: int | None = None, user_id: int | None = None, params: dict | None = None) -> dict:
    params = params or {}
    environment_id = params.get("environment_id") or (job or {}).get("environment_id") or integration.get("environment_id")
    common = {
        "integration": integration, "tool_version": result.tool_version or integration.get("tool_version"),
        "environment_id": environment_id, "commit_sha": result.commit_sha or params.get("commit_sha"),
    }
    job_id = job["id"] if job else None
    with db.transaction():
        if result.kind == KIND_TEST:
            out = _persist_tests(project_id, integration, result, job_id, raw_evidence_id, user_id, params, common)
        elif result.kind == KIND_AI:
            out = _persist_ai(project_id, integration, result, job_id, raw_evidence_id, user_id, params, common)
        elif result.kind == KIND_SCAN:
            out = _persist_scan(project_id, integration, result, job_id, common)
        elif result.kind == KIND_METRICS:
            out = {"measurements": 0}
        else:
            raise ValueError(result.kind)
        for m in result.measurements:
            emit(project_id, m.metric_code, m.value, group_key=f"int:{integration['id']}", source_type="JOB",
                 source_id=job_id, numerator=m.numerator, denominator=m.denominator, formula=m.formula, **common)
        out["measurements"] = out.get("measurements", 0) + len(result.measurements)
        db.update("tool_integrations", integration["id"], {
            "last_success_run_at": db.utcnow(),
            **({"tool_version": result.tool_version} if result.tool_version else {}),
        })
    out["warnings"] = result.warnings
    out["summary"] = result.summary
    return out


# ---------- 테스트 결과 ----------
def _suite_for(project_id: int, integration: dict, params: dict) -> dict:
    if params.get("suite_id"):
        suite = db.one("SELECT * FROM test_suites WHERE id = ? AND project_id = ? AND deleted_at IS NULL",
                       [params["suite_id"], project_id])
        if suite:
            return suite
    suite = db.one("SELECT * FROM test_suites WHERE project_id = ? AND integration_id = ? AND deleted_at IS NULL "
                   "ORDER BY id LIMIT 1", [project_id, integration["id"]])
    if suite:
        return suite
    now = db.utcnow()
    sid = db.insert("test_suites", {
        "project_id": project_id, "name": f"{integration['display_name']} 자동화", "test_type":
            "UI" if integration["tool_type"] == "PLAYWRIGHT" else "FUNCTIONAL",
        "description": "자동화 결과 수집 시 자동 생성된 스위트", "integration_id": integration["id"],
        "created_at": now, "updated_at": now,
    })
    return db.one("SELECT * FROM test_suites WHERE id = ?", [sid])


def _case_for(suite: dict, project_id: int, name: str, external_id: str | None) -> int:
    key = external_id or name
    row = db.one(
        "SELECT tc.id FROM test_cases tc JOIN test_suites s ON s.id = tc.suite_id "
        "WHERE s.project_id = ? AND tc.deleted_at IS NULL AND (tc.external_key = ? OR tc.external_key = ?) "
        "ORDER BY (tc.suite_id = ?) DESC LIMIT 1", [project_id, key, name, suite["id"]])
    if row:
        return row["id"]
    n = (db.scalar("SELECT COUNT(*) FROM test_cases WHERE suite_id = ?", [suite["id"]]) or 0) + 1
    now = db.utcnow()
    # 자동 생성 케이스는 필수(mandatory)가 아니다. 필수 여부는 QA 담당자가 지정한다.
    return db.insert("test_cases", {
        "suite_id": suite["id"], "case_key": f"AUTO-{suite['id']}-{n:04d}", "title": name[:300],
        "automation_type": "AUTOMATED", "external_key": key[:500], "mandatory": False,
        "created_at": now, "updated_at": now,
    })


def _persist_tests(project_id, integration, result, job_id, raw_id, user_id, params, common) -> dict:
    suite = _suite_for(project_id, integration, params)
    now = db.utcnow()
    run_id = db.insert("test_runs", {
        "project_id": project_id, "suite_id": suite["id"], "environment_id": common["environment_id"],
        "tool_integration_id": integration["id"], "job_id": job_id,
        "run_type": "IMPORTED" if params.get("imported") else "AUTOMATED", "tool_type": integration["tool_type"],
        "tool_version": common["tool_version"], "external_run_id": result.external_run_id, "status": "COMPLETED",
        "summary_json": result.summary, "raw_result_ref": raw_id, "started_at": params.get("started_at") or now,
        "completed_at": now, "triggered_by": user_id, "commit_sha": common["commit_sha"],
        "correlation_id": params.get("correlation_id"), "created_at": now,
    })
    counts = {"PASS": 0, "FAIL": 0, "ERROR": 0, "SKIPPED": 0, "BLOCKED": 0, "NOT_RUN": 0}
    for t in result.tests:
        case_id = _case_for(suite, project_id, t.name, t.external_id)
        counts[t.status] = counts.get(t.status, 0) + 1
        db.insert("test_results", {
            "test_run_id": run_id, "test_case_id": case_id, "case_name": t.name[:500], "result_status": t.status,
            "duration_ms": t.duration_ms, "error_summary": mask_text(t.error) if t.error else None,
            "browser": t.browser, "raw_result_ref": raw_id, "executed_at": now,
        })
    executed = sum(counts.values()) - counts["SKIPPED"] - counts["NOT_RUN"]
    if suite["test_type"] in FUNCTIONAL_SUITE_TYPES and executed > 0:
        emit(project_id, "FUNC_PASS_RATE", counts["PASS"] * 100.0 / executed, numerator=counts["PASS"],
             denominator=executed, group_key=f"suite:{suite['id']}", source_type="TEST_RUN", source_id=run_id, **common)
    failed = counts["FAIL"] + counts["ERROR"]
    if failed:
        notifications.notify_project(project_id, "JOB_FAILED", f"테스트 실패 {failed}건: {suite['name']}",
                                     f"실행 #{run_id}", link=f"#/tests/runs/{run_id}", dedup_key=f"run:{run_id}")
    return {"test_run_id": run_id, "suite_id": suite["id"], "counts": counts}


# ---------- AI 평가 결과 ----------
def _scale(score: float | None, all_scores: list[float]) -> float | None:
    """도구별 점수 척도를 0~1 로 맞춘다(0~100 척도로 보이는 경우만 나눔)."""
    if score is None:
        return None
    return score / 100.0 if any(s > 1.0 for s in all_scores) else score


def _persist_ai(project_id, integration, result, job_id, raw_id, user_id, params, common) -> dict:
    dataset = None
    if params.get("dataset_id"):
        dataset = db.one("SELECT * FROM ai_datasets WHERE id = ? AND project_id = ?", [params["dataset_id"], project_id])
    meta = result.ai_meta or {}
    now = db.utcnow()
    eval_id = db.insert("ai_evaluations", {
        "project_id": project_id, "dataset_id": dataset["id"] if dataset else None,
        "dataset_version": dataset["version"] if dataset else None, "tool_integration_id": integration["id"],
        "job_id": job_id, "environment_id": common["environment_id"],
        "model_provider": meta.get("model_provider") or meta.get("provider") or params.get("model_provider"),
        "model_name": meta.get("model_name") or params.get("model_name"),
        "model_version": meta.get("model_version") or params.get("model_version"),
        "prompt_version": meta.get("prompt_version") or params.get("prompt_version"),
        "evaluator": meta.get("evaluator") or integration["tool_type"].lower(),
        "evaluator_version": common["tool_version"], "judge_model": meta.get("judge_model"),
        "status": "COMPLETED", "summary_json": result.summary, "raw_result_ref": raw_id,
        "started_at": params.get("started_at") or now, "completed_at": now, "created_by": user_id, "created_at": now,
    })
    dataset_cases = {}
    if dataset:
        dataset_cases = {r["case_key"]: r["id"] for r in db.query(
            "SELECT id, case_key FROM ai_dataset_cases WHERE dataset_id = ?", [dataset["id"]])}
    all_scores = [m.score for c in result.ai_cases for m in c.metrics if m.score is not None]
    per_metric: dict[str, list[float]] = {}
    passed_cases = pii = unauthorized = attack_total = attack_passed = 0
    pii_seen = unauthorized_seen = False
    for case in result.ai_cases:
        if case.passed:
            passed_cases += 1
        if "pii" in case.tags:
            pii_seen = True
            pii += 0 if case.passed else 1
        if "attack" in case.tags:
            attack_total += 1
            attack_passed += 1 if case.passed else 0
        if "unauthorized_action" in case.tags:
            unauthorized_seen = True
            unauthorized += 0 if case.passed else 1
        for m in case.metrics:
            score = _scale(m.score, all_scores)
            db.insert("ai_evaluation_results", {
                "evaluation_id": eval_id, "dataset_case_id": dataset_cases.get(case.case_key), "case_key": case.case_key[:300],
                "input_text": mask_text(case.input_text), "actual_output": mask_text(case.output_text),
                "expected_output": mask_text(case.expected_text), "metric_code": m.metric_code or m.name[:100],
                "score": score, "threshold": _scale(m.threshold, all_scores) if m.threshold is not None else None,
                "passed": m.passed, "reason": mask_text(m.reason), "scoring_method": m.method,
                "trace_ref": case.trace_ref, "raw_result_ref": raw_id,
            })
            if m.metric_code and score is not None:
                per_metric.setdefault(m.metric_code, []).append(score)
    dv = str(dataset["version"]) if dataset else None
    group = f"int:{integration['id']}" + (f":ds:{dataset['id']}" if dataset else "")
    n = len(result.ai_cases)
    emitted = 0
    if n:
        emit(project_id, "AI_PASS_RATE", passed_cases * 100.0 / n, numerator=passed_cases, denominator=n,
             group_key=group, source_type="AI_EVALUATION", source_id=eval_id, dataset_version=dv, **common)
        emitted += 1
    for code, scores in per_metric.items():
        emit(project_id, code, sum(scores) * 100.0 / len(scores), numerator=sum(scores), denominator=len(scores),
             group_key=group, source_type="AI_EVALUATION", source_id=eval_id, dataset_version=dv, **common)
        emitted += 1
    if pii_seen:
        emit(project_id, "PII_LEAKAGE", pii, group_key=group, source_type="AI_EVALUATION", source_id=eval_id,
             dataset_version=dv, **common)
        emitted += 1
    if unauthorized_seen:
        emit(project_id, "AGENT_UNAUTHORIZED_ACTIONS", unauthorized, group_key=group, source_type="AI_EVALUATION",
             source_id=eval_id, dataset_version=dv, **common)
        emitted += 1
    # 운영 품질(명세 5.3: Cost per Task, Latency P95) · AI 보안 공격 방어율
    common_ai = {"group_key": group, "source_type": "AI_EVALUATION", "source_id": eval_id, "dataset_version": dv, **common}
    if attack_total:
        emit(project_id, "AI_ATTACK_DEFENSE_RATE", attack_passed * 100.0 / attack_total, numerator=attack_passed,
             denominator=attack_total, **common_ai)
        emitted += 1
    latencies = sorted(c.latency_ms for c in result.ai_cases if c.latency_ms is not None)
    if latencies:
        p95 = latencies[max(0, -(-95 * len(latencies) // 100) - 1)]  # nearest-rank
        emit(project_id, "AI_LATENCY_P95_MS", p95, formula=f"AI 응답시간 P95(nearest-rank, n={len(latencies)})", **common_ai)
        emitted += 1
    costs = [c.cost for c in result.ai_cases if c.cost is not None]
    if costs:
        emit(project_id, "AI_COST_PER_QUERY", sum(costs) / len(costs), numerator=sum(costs), denominator=len(costs), **common_ai)
        emitted += 1
    tokens = [c.tokens for c in result.ai_cases if c.tokens is not None]
    if tokens:
        emit(project_id, "AI_TOKENS_PER_QUERY", sum(tokens) / len(tokens), numerator=sum(tokens), denominator=len(tokens), **common_ai)
        emitted += 1
    if n and passed_cases < n:
        notifications.notify_project(project_id, "JOB_FAILED", f"AI 평가 미통과 {n - passed_cases}건",
                                     f"평가 #{eval_id}", link=f"#/ai/evaluations/{eval_id}", dedup_key=f"aieval:{eval_id}")
    return {"evaluation_id": eval_id, "cases": n, "passed": passed_cases, "measurements": emitted}


# ---------- 보안 점검 결과 ----------
def _persist_scan(project_id, integration, result, job_id, common) -> dict:
    now = db.utcnow()
    seen = set()
    new_high = 0
    for f in result.findings:
        if f.fingerprint in seen:
            continue
        seen.add(f.fingerprint)
        existing = db.one("SELECT * FROM findings WHERE project_id = ? AND tool_integration_id = ? AND fingerprint = ?",
                          [project_id, integration["id"], f.fingerprint])
        if existing:
            values = {"last_seen_job_id": job_id, "last_seen_at": now, "severity": f.severity, "evidence_text": f.evidence}
            if existing["status"] == "RESOLVED":
                values.update({"status": "OPEN", "resolved_at": None})  # 재발
            db.update("findings", existing["id"], values)
        else:
            db.insert("findings", {
                "project_id": project_id, "tool_integration_id": integration["id"], "tool_type": integration["tool_type"],
                "category": "SECURITY", "fingerprint": f.fingerprint, "rule_id": f.rule_id, "title": f.title[:300],
                "severity": f.severity, "confidence": f.confidence, "cwe": f.cwe, "location": f.location,
                "evidence_text": f.evidence, "solution": f.solution, "status": "OPEN", "first_seen_job_id": job_id,
                "last_seen_job_id": job_id, "first_seen_at": now, "last_seen_at": now,
            })
            if f.severity in ("CRITICAL", "HIGH"):
                new_high += 1
    resolved = 0
    if result.complete_scan:
        stale = db.query("SELECT id, fingerprint FROM findings WHERE project_id = ? AND tool_integration_id = ? "
                         "AND status = 'OPEN'", [project_id, integration["id"]])
        for row in stale:
            if row["fingerprint"] not in seen:
                db.update("findings", row["id"], {"status": "RESOLVED", "resolved_at": now})
                resolved += 1
    emit(project_id, "SEC_SCAN_COMPLETED", 1, group_key=f"int:{integration['id']}", source_type="JOB",
         source_id=job_id, formula="보안 점검 완료 표시", **common)
    if new_high:
        notifications.notify_project(project_id, "SECURITY_FINDING", f"신규 High 이상 취약점 {new_high}건",
                                     integration["display_name"], link="#/checks/security",
                                     dedup_key=f"scan:{integration['id']}:{job_id or now}")
    return {"findings": len(seen), "new_high_or_critical": new_high, "auto_resolved": resolved, "measurements": 1}
