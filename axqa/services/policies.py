"""품질 정책·지표·가중치 관리(명세 4.3, 7장).

정책은 버전으로 관리한다. 수정은 항상 새 DRAFT 버전을 만들고, 승인(approve) 시
ACTIVE 가 되며 이전 ACTIVE 버전은 RETIRED 된다. 점수 스냅샷은 정책 버전을 함께 저장하므로
기준 변경 전후 점수를 구분할 수 있다(명세 5.3.1).
"""
from __future__ import annotations

from .. import db
from . import audit, catalog


class PolicyError(Exception):
    def __init__(self, code: str, message: str, details: list | None = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or []


def get_policy(policy_id: int) -> dict | None:
    policy = db.one("SELECT * FROM quality_policies WHERE id = ?", [policy_id])
    if not policy:
        return None
    policy["areas"] = db.query(
        "SELECT area_code, weight FROM quality_areas WHERE policy_id = ? ORDER BY id", [policy_id]
    )
    policy["metrics"] = db.query("SELECT * FROM quality_metrics WHERE policy_id = ? ORDER BY id", [policy_id])
    for m in policy["metrics"]:
        m["mandatory"] = bool(m["mandatory"])
        m["enabled"] = bool(m["enabled"])
    policy["na_redistribution"] = bool(policy["na_redistribution"])
    return policy


def active_policy(project_id: int) -> dict | None:
    pid = db.scalar(
        "SELECT id FROM quality_policies WHERE project_id = ? AND status = 'ACTIVE' ORDER BY version DESC LIMIT 1",
        [project_id],
    )
    return get_policy(pid) if pid else None


def list_policies(project_id: int) -> list[dict]:
    return db.query(
        "SELECT p.*, u.display_name AS approved_by_name FROM quality_policies p "
        "LEFT JOIN users u ON u.id = p.approved_by WHERE p.project_id = ? ORDER BY p.version DESC",
        [project_id],
    )


def template_definition(template_code: str) -> dict:
    tpl = catalog.TEMPLATES.get(template_code)
    if not tpl:
        raise PolicyError("UNKNOWN_TEMPLATE", f"알 수 없는 템플릿: {template_code}")
    metrics = []
    for code in tpl["metrics"]:
        name, area, direction, unit, formula, target, warning, blocking, mandatory = catalog.METRICS[code]
        if area not in tpl["areas"]:
            continue
        metrics.append({
            "metric_code": code, "metric_name": name, "category": area, "direction": direction, "unit": unit,
            "formula_definition": formula, "target_value": target, "warning_value": warning,
            "blocking_value": blocking, "weight": 1, "mandatory": mandatory, "enabled": True,
        })
    return {
        "policy_name": tpl["name"], "template_code": template_code, "na_redistribution": True,
        "areas": [{"area_code": a, "weight": w} for a, w in tpl["areas"].items()],
        "metrics": metrics,
    }


def validate(defn: dict) -> None:
    errors = []
    areas = defn.get("areas") or []
    codes = set()
    total = 0.0
    for a in areas:
        if a.get("area_code") not in catalog.AREAS:
            errors.append({"field": "areas", "message": f"알 수 없는 영역: {a.get('area_code')}"})
            continue
        if a["area_code"] in codes:
            errors.append({"field": "areas", "message": f"중복 영역: {a['area_code']}"})
        codes.add(a["area_code"])
        try:
            w = float(a.get("weight"))
        except (TypeError, ValueError):
            errors.append({"field": "areas", "message": f"{a['area_code']} 가중치가 숫자가 아닙니다."})
            continue
        if w < 0:
            errors.append({"field": "areas", "message": "가중치는 0 이상이어야 합니다."})
        total += w
    if abs(total - 100) > 0.001:
        errors.append({"field": "areas", "message": f"영역 가중치 합계는 100이어야 합니다(현재 {total:g})."})
    seen = set()
    for m in defn.get("metrics") or []:
        code = m.get("metric_code")
        if code in seen:
            errors.append({"field": "metrics", "message": f"중복 지표: {code}"})
        seen.add(code)
        if m.get("category") not in codes:
            errors.append({"field": "metrics", "message": f"{code}: 정책에 없는 영역({m.get('category')})"})
        if m.get("direction") not in ("HIGHER", "LOWER"):
            errors.append({"field": "metrics", "message": f"{code}: direction 은 HIGHER/LOWER"})
        try:
            t, w, b = float(m["target_value"]), float(m["warning_value"]), float(m["blocking_value"])
        except (KeyError, TypeError, ValueError):
            errors.append({"field": "metrics", "message": f"{code}: 목표/경고/차단 값이 필요합니다."})
            continue
        if m.get("direction") == "HIGHER" and not (t >= w >= b):
            errors.append({"field": "metrics", "message": f"{code}: HIGHER 지표는 목표 ≥ 경고 ≥ 차단 이어야 합니다."})
        if m.get("direction") == "LOWER" and not (t <= w <= b):
            errors.append({"field": "metrics", "message": f"{code}: LOWER 지표는 목표 ≤ 경고 ≤ 차단 이어야 합니다."})
        if float(m.get("weight", 1)) < 0:
            errors.append({"field": "metrics", "message": f"{code}: 가중치는 0 이상"})
        if not m.get("formula_definition"):
            errors.append({"field": "metrics", "message": f"{code}: 산식(formula_definition)이 필요합니다."})
    if errors:
        raise PolicyError("INVALID_POLICY", "정책 정의가 올바르지 않습니다.", errors)


def create_version(project_id: int, defn: dict, user_id: int, change_reason: str | None) -> int:
    """새 DRAFT 버전을 만든다. defn 형식은 template_definition()의 반환값과 같다."""
    validate(defn)
    with db.transaction():
        version = (db.scalar("SELECT MAX(version) FROM quality_policies WHERE project_id = ?", [project_id]) or 0) + 1
        pid = db.insert("quality_policies", {
            "project_id": project_id, "version": version, "policy_name": defn.get("policy_name") or f"정책 v{version}",
            "template_code": defn.get("template_code"), "status": "DRAFT",
            "na_redistribution": bool(defn.get("na_redistribution", True)), "change_reason": change_reason,
            "created_by": user_id, "created_at": db.utcnow(),
        })
        for a in defn["areas"]:
            db.insert("quality_areas", {"policy_id": pid, "area_code": a["area_code"], "weight": float(a["weight"])})
        for m in defn.get("metrics") or []:
            db.insert("quality_metrics", {
                "policy_id": pid, "metric_code": m["metric_code"], "metric_name": m.get("metric_name") or m["metric_code"],
                "category": m["category"], "direction": m["direction"], "unit": m.get("unit"),
                "formula_definition": m["formula_definition"], "target_value": float(m["target_value"]),
                "warning_value": float(m["warning_value"]), "blocking_value": float(m["blocking_value"]),
                "weight": float(m.get("weight", 1)), "mandatory": bool(m.get("mandatory")),
                "enabled": bool(m.get("enabled", True)),
            })
        audit.log("POLICY_CREATE", "quality_policy", pid, project_id, {"version": version, "reason": change_reason}, after=defn)
    return pid


def approve(policy_id: int, user_id: int) -> None:
    policy = get_policy(policy_id)
    if policy["status"] != "DRAFT":
        raise PolicyError("INVALID_STATE", "DRAFT 상태의 정책만 승인할 수 있습니다.")
    with db.transaction():
        db.execute(
            "UPDATE quality_policies SET status = 'RETIRED' WHERE project_id = ? AND status = 'ACTIVE'",
            [policy["project_id"]],
        )
        db.update("quality_policies", policy_id, {
            "status": "ACTIVE", "approved_by": user_id, "approved_at": db.utcnow(), "effective_from": db.utcnow(),
        })
        audit.log("POLICY_APPROVE", "quality_policy", policy_id, policy["project_id"], {"version": policy["version"]})


def ensure_default_policy(project_id: int, project_type: str, user_id: int) -> int:
    """프로젝트 생성 시 유형에 맞는 예시 정책을 DRAFT→ACTIVE 로 만든다(이후 프로젝트별 조정 대상)."""
    template = "GENERAL_SI" if project_type in ("SI", "DATA", "CLOUD", "OPERATION") else "AX_RAG"
    pid = create_version(project_id, template_definition(template), user_id, "프로젝트 생성 시 기본 템플릿 적용")
    approve(pid, user_id)
    return pid
