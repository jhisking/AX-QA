"""통합 품질 점수·품질 게이트 계산(명세 7장).

계산 순서
1) 지표 값 수집
   - 플랫폼 파생 지표(결함 수, 실행률, 커버리지, 보안 취약점 수)는 현재 DB에서 계산한다.
   - 도구 지표는 measurements 표에서 그룹(도구 연계/스위트)별 최신값을 모아 집계한다.
     모든 그룹에 분자·분모가 있으면 Σ분자/Σ분모, 아니면 최악값(LOWER=최대, HIGHER=최소)을 쓴다.
2) 지표별 정규화 점수(0~100)와 PASS/WARN/FAIL 판정(catalog.py 주석 참조). 값이 없으면 N/A.
3) 영역 점수 = 측정된 지표들의 가중 평균. 측정 지표가 없으면 영역 N/A(0점 아님).
4) 종합 점수 = Σ(영역점수 × 영역가중치)/100
   - na_redistribution=True 이면 N/A 영역 가중치를 제외하고 측정된 가중치 합으로 나눈다.
5) 게이트: 필수 지표 FAIL → FAIL, 필수 지표 N/A → HOLD(미실행은 PASS 아님),
   그 외 FAIL/WARN 존재 → WARN, 전부 PASS → PASS, 측정값이 전혀 없으면 NO_DATA.

결과에는 지표별 값·분자·분모·산식·출처(도구, 버전, 측정시각, measurement id)를 모두 담아
같은 입력으로 다시 계산할 수 있게 한다(명세 0장 규칙 6).
"""
from __future__ import annotations

from typing import Any

from .. import db
from . import catalog

CLOSED_DEFECT_STATUSES = ("VERIFIED", "CLOSED", "REJECTED")


# ---------- 1. 지표 값 수집 ----------
def _period_clause(column: str, start: str | None, end: str | None, params: list) -> str:
    sql = ""
    if start:
        sql += f" AND {column} >= ?"
        params.append(start)
    if end:
        sql += f" AND {column} <= ?"
        params.append(end)
    return sql


def _platform_value(code: str, project_id: int, start: str | None, end: str | None,
                    environment_id: int | None) -> dict | None:
    if code in ("OPEN_CRITICAL_DEFECTS", "OPEN_HIGH_DEFECTS"):
        sev = "CRITICAL" if code == "OPEN_CRITICAL_DEFECTS" else "HIGH"
        params: list = [project_id, sev, *CLOSED_DEFECT_STATUSES]
        env_sql = ""
        if environment_id:
            env_sql = " AND environment_id = ?"
            params.append(environment_id)
        n = db.scalar(
            "SELECT COUNT(*) FROM defects WHERE project_id = ? AND severity = ? AND deleted_at IS NULL "
            f"AND status NOT IN (?, ?, ?){env_sql}", params,
        )
        return {"value": n, "numerator": n, "denominator": None, "source": {"type": "PLATFORM", "table": "defects"}}

    if code in ("SEC_CRITICAL_VULNS", "SEC_HIGH_VULNS", "SEC_MEDIUM_VULNS"):
        sev = code.split("_")[1]
        n = db.scalar(
            "SELECT COUNT(*) FROM findings WHERE project_id = ? AND category = 'SECURITY' AND severity = ? AND status = 'OPEN'",
            [project_id, sev],
        )
        scans = db.scalar(
            "SELECT COUNT(*) FROM findings WHERE project_id = ? AND category = 'SECURITY'", [project_id]
        ) + db.scalar(
            "SELECT COUNT(*) FROM measurements WHERE project_id = ? AND metric_code = 'SEC_SCAN_COMPLETED'", [project_id]
        )
        if not scans:
            return None  # 보안 점검을 한 번도 하지 않았으면 0건이 아니라 N/A
        return {"value": n, "numerator": n, "denominator": None, "source": {"type": "PLATFORM", "table": "findings"}}

    if code == "TEST_EXEC_RATE":
        total = db.scalar(
            "SELECT COUNT(*) FROM test_cases tc JOIN test_suites s ON s.id = tc.suite_id "
            "WHERE s.project_id = ? AND tc.mandatory = 1 AND tc.status = 'ACTIVE' AND tc.deleted_at IS NULL "
            "AND s.deleted_at IS NULL", [project_id],
        )
        if not total:
            return None
        params = [project_id]
        period = _period_clause("tr.executed_at", start, end, params)
        env_sql = ""
        if environment_id:
            env_sql = " AND r.environment_id = ?"
            params.append(environment_id)
        executed = db.scalar(
            "SELECT COUNT(DISTINCT tc.id) FROM test_cases tc JOIN test_suites s ON s.id = tc.suite_id "
            "JOIN test_results tr ON tr.test_case_id = tc.id JOIN test_runs r ON r.id = tr.test_run_id "
            "WHERE s.project_id = ? AND tc.mandatory = 1 AND tc.status = 'ACTIVE' AND tc.deleted_at IS NULL "
            f"AND tr.result_status NOT IN ('NOT_RUN'){period}{env_sql}", params,
        )
        return {"value": round(executed * 100.0 / total, 2), "numerator": executed, "denominator": total,
                "source": {"type": "PLATFORM", "table": "test_results"}}

    if code == "REQ_COVERAGE":
        total = db.scalar(
            "SELECT COUNT(*) FROM requirements WHERE project_id = ? AND deleted_at IS NULL AND status = 'ACTIVE'",
            [project_id],
        )
        if not total:
            return None
        covered = db.scalar(
            "SELECT COUNT(DISTINCT r.id) FROM requirements r JOIN test_cases tc ON tc.requirement_id = r.id "
            "WHERE r.project_id = ? AND r.deleted_at IS NULL AND r.status = 'ACTIVE' AND tc.deleted_at IS NULL",
            [project_id],
        )
        return {"value": round(covered * 100.0 / total, 2), "numerator": covered, "denominator": total,
                "source": {"type": "PLATFORM", "table": "requirements"}}
    return None


PLATFORM_METRICS = {
    "OPEN_CRITICAL_DEFECTS", "OPEN_HIGH_DEFECTS", "SEC_CRITICAL_VULNS", "SEC_HIGH_VULNS", "SEC_MEDIUM_VULNS",
    "TEST_EXEC_RATE", "REQ_COVERAGE",
}


def measured_value(code: str, direction: str, project_id: int, start: str | None, end: str | None,
                   environment_id: int | None, integration_id: int | None = None, commit_sha: str | None = None) -> dict | None:
    params: list = [project_id, code]
    extra = _period_clause("measured_at", start, end, params)
    if environment_id:
        extra += " AND (environment_id = ? OR environment_id IS NULL)"
        params.append(environment_id)
    if integration_id:
        extra += " AND tool_integration_id = ?"
        params.append(integration_id)
    if commit_sha:
        extra += " AND commit_sha LIKE ?"
        params.append(commit_sha.strip() + "%")
    # 그룹별 최신 측정값
    rows = db.query(
        "SELECT * FROM measurements m WHERE id IN ("
        "  SELECT MAX(id) FROM measurements WHERE project_id = ? AND metric_code = ?" + extra +
        "  GROUP BY group_key)",
        params,
    )
    if not rows:
        return None
    if all(r["numerator"] is not None and r["denominator"] for r in rows):
        num = sum(r["numerator"] for r in rows)
        den = sum(r["denominator"] for r in rows)
        scale = 100.0 if (rows[0]["unit"] == "%") else 1.0
        value = round(num * scale / den, 4) if den else None
        method = "Σ분자/Σ분모"
    else:
        values = [r["value"] for r in rows]
        value = max(values) if direction == "LOWER" else min(values)
        num = den = None
        method = "그룹별 최악값"
    if value is None:
        return None
    return {
        "value": value, "numerator": num, "denominator": den,
        "source": {
            "type": "MEASUREMENTS", "aggregation": method,
            "measurements": [
                {"id": r["id"], "tool_type": r["tool_type"], "tool_version": r["tool_version"],
                 "group_key": r["group_key"], "value": r["value"], "numerator": r["numerator"],
                 "denominator": r["denominator"], "measured_at": r["measured_at"],
                 "dataset_version": r["dataset_version"], "commit_sha": r["commit_sha"],
                 "source_type": r["source_type"], "source_id": r["source_id"]}
                for r in rows
            ],
        },
    }


# ---------- 2. 판정·정규화 ----------
def judge(value: float, direction: str, target: float, warning: float, blocking: float) -> str:
    if direction == "HIGHER":
        if value < blocking:
            return "FAIL"
        if value < warning:
            return "WARN"
        return "PASS"
    if value >= blocking:
        return "FAIL"
    if value > warning:
        return "WARN"
    return "PASS"


def normalize(value: float, direction: str, target: float, blocking: float) -> float:
    if direction == "HIGHER":
        if value >= target:
            return 100.0
        if value <= blocking or target == blocking:
            return 0.0
        return round((value - blocking) / (target - blocking) * 100, 2)
    if value <= target:
        return 100.0
    if value >= blocking or target == blocking:
        return 0.0
    return round((blocking - value) / (blocking - target) * 100, 2)


# ---------- 3~5. 종합 ----------
def wilson_interval(successes: float, n: float, z: float = 1.96) -> tuple[float, float] | None:
    """비율 지표의 95% 신뢰구간(Wilson score). 표본이 작을 때도 안정적이다(명세 5.3.1)."""
    if not n:
        return None
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return round(max(0.0, center - half) * 100, 2), round(min(1.0, center + half) * 100, 2)


# 분자·분모가 '건수'인 비율 지표(신뢰구간 계산 대상)
PROPORTION_METRICS = {"FUNC_PASS_RATE", "TEST_EXEC_RATE", "REQ_COVERAGE", "PERF_ERROR_RATE", "PERF_CHECK_PASS_RATE",
                      "AI_PASS_RATE", "DATA_VALIDATION_PASS_RATE", "AI_ATTACK_DEFENSE_RATE", "REFUSAL_ACCURACY",
                      "SOURCE_ACCURACY", "AGENT_HITL_COMPLIANCE"}
SMALL_SAMPLE = 30


def calculate(policy: dict, project_id: int, period_start: str | None = None, period_end: str | None = None,
              environment_id: int | None = None, integration_id: int | None = None,
              commit_sha: str | None = None) -> dict[str, Any]:
    metrics_out = []
    for m in policy["metrics"]:
        if not m["enabled"]:
            continue
        code = m["metric_code"]
        if code in PLATFORM_METRICS:
            measured = _platform_value(code, project_id, period_start, period_end, environment_id)
        else:
            measured = measured_value(code, m["direction"], project_id, period_start, period_end, environment_id,
                                      integration_id, commit_sha)
        item = {
            "metric_code": code, "metric_name": m["metric_name"], "area": m["category"],
            "direction": m["direction"], "unit": m["unit"], "formula": m["formula_definition"],
            "target": m["target_value"], "warning": m["warning_value"], "blocking": m["blocking_value"],
            "weight": m["weight"], "mandatory": bool(m["mandatory"]),
        }
        if measured is None:
            item.update({"value": None, "status": "N/A", "score": None, "numerator": None,
                         "denominator": None, "source": None})
        else:
            v = float(measured["value"])
            item.update({
                "value": v, "numerator": measured["numerator"], "denominator": measured["denominator"],
                "status": judge(v, m["direction"], m["target_value"], m["warning_value"], m["blocking_value"]),
                "score": normalize(v, m["direction"], m["target_value"], m["blocking_value"]),
                "source": measured["source"],
            })
            n = measured["denominator"]
            if code in PROPORTION_METRICS and n and measured["numerator"] is not None:
                item["ci95"] = wilson_interval(measured["numerator"], n)
            item["sample_size"] = n
            item["small_sample"] = bool(n) and n < SMALL_SAMPLE
        metrics_out.append(item)

    areas_out = []
    for a in policy["areas"]:
        members = [x for x in metrics_out if x["area"] == a["area_code"] and x["score"] is not None]
        wsum = sum(x["weight"] for x in members)
        score = round(sum(x["score"] * x["weight"] for x in members) / wsum, 2) if wsum > 0 else None
        areas_out.append({
            "area_code": a["area_code"], "area_name": catalog.AREAS.get(a["area_code"], a["area_code"]),
            "weight": a["weight"], "score": score,
            "measured_metrics": len(members),
            "total_metrics": len([x for x in metrics_out if x["area"] == a["area_code"]]),
        })

    measured_areas = [a for a in areas_out if a["score"] is not None]
    measured_weight = sum(a["weight"] for a in measured_areas)
    if not measured_areas:
        total = None
    elif policy["na_redistribution"]:
        total = round(sum(a["score"] * a["weight"] for a in measured_areas) / measured_weight, 2) if measured_weight else None
    else:
        total = round(sum(a["score"] * a["weight"] for a in measured_areas) / 100.0, 2)

    reasons = []
    for x in metrics_out:
        if x["mandatory"] and x["status"] == "FAIL":
            reasons.append({"level": "FAIL", "metric_code": x["metric_code"], "message": f"필수 지표 기준 미달: {x['metric_name']}"})
        elif x["mandatory"] and x["status"] == "N/A":
            reasons.append({"level": "HOLD", "metric_code": x["metric_code"], "message": f"필수 지표 미측정: {x['metric_name']}"})
        elif x["status"] in ("FAIL", "WARN"):
            reasons.append({"level": "WARN", "metric_code": x["metric_code"], "message": f"{x['metric_name']} {x['status']}"})
    levels = {r["level"] for r in reasons}
    if not any(x["status"] != "N/A" for x in metrics_out):
        gate = "NO_DATA"
    elif "FAIL" in levels:
        gate = "FAIL"
    elif "HOLD" in levels:
        gate = "HOLD"
    elif "WARN" in levels:
        gate = "WARN"
    else:
        gate = "PASS"

    return {
        "policy_id": policy["id"], "policy_version": policy["version"], "policy_name": policy["policy_name"],
        "na_redistribution": policy["na_redistribution"], "total_score": total, "gate_status": gate,
        "gate_reasons": reasons, "areas": areas_out, "metrics": metrics_out,
        "period_start": period_start, "period_end": period_end or db.utcnow(), "environment_id": environment_id,
        "filters": {"integration_id": integration_id, "commit_sha": commit_sha},
        "counts": {
            "metrics": len(metrics_out),
            "measured": len([x for x in metrics_out if x["status"] != "N/A"]),
            "not_measured": len([x for x in metrics_out if x["status"] == "N/A"]),
            "critical_open_defects": next((x["value"] for x in metrics_out if x["metric_code"] == "OPEN_CRITICAL_DEFECTS"), None),
        },
        "calculated_at": db.utcnow(),
    }


def save_snapshot(project_id: int, result: dict, trigger: str, user_id: int | None) -> int:
    return db.insert("quality_snapshots", {
        "project_id": project_id, "policy_id": result["policy_id"], "policy_version": result["policy_version"],
        "environment_id": result["environment_id"], "period_start": result["period_start"],
        "period_end": result["period_end"], "total_score": result["total_score"],
        "gate_status": result["gate_status"], "metrics_json": result, "trigger": trigger,
        "calculated_by": user_id, "calculated_at": result["calculated_at"],
    })


def recalculate(project_id: int, trigger: str, user_id: int | None = None) -> dict | None:
    """활성 정책으로 재계산하고 스냅샷을 저장한다. 게이트가 FAIL 로 바뀌면 알림을 보낸다."""
    from . import policies, notifications
    policy = policies.active_policy(project_id)
    if not policy:
        return None
    previous = db.one(
        "SELECT gate_status FROM quality_snapshots WHERE project_id = ? AND environment_id IS NULL ORDER BY id DESC LIMIT 1",
        [project_id],
    )
    result = calculate(policy, project_id)
    sid = save_snapshot(project_id, result, trigger, user_id)
    if result["gate_status"] == "FAIL" and (not previous or previous["gate_status"] != "FAIL"):
        notifications.notify_project(project_id, "GATE_FAILED", "품질 게이트 실패",
                                     "; ".join(r["message"] for r in result["gate_reasons"] if r["level"] == "FAIL"),
                                     link="#/dashboard", dedup_key=f"gate:{project_id}:{sid}")
    result["snapshot_id"] = sid
    return result
