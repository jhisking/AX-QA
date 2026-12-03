"""프로젝트 템플릿·복제(명세 4.3 '프로젝트 템플릿 제공', 1.2 여러 프로젝트 재사용).

템플릿은 사업 유형별로 기본 품질 정책 + 테스트 스위트 구성 + 환경 이름을 만든다.
기존 프로젝트 복제는 승인된 정책(새 버전), 요구사항, 스위트·케이스를 복사한다(실행 결과·결함·비밀정보는 복사하지 않음).
"""
from __future__ import annotations

from .. import db
from . import audit, policies

PROJECT_TEMPLATES: dict[str, dict] = {
    "SI_STANDARD": {
        "name": "SI 구축·고도화 표준", "policy": "GENERAL_SI",
        "suites": [("기능 테스트", "FUNCTIONAL"), ("API 테스트", "API"), ("화면(E2E) 테스트", "UI"), ("통합 테스트", "INTEGRATION"),
                   ("회귀 테스트", "REGRESSION"), ("성능 테스트", "PERFORMANCE"), ("보안 점검", "SECURITY")],
        "environments": [("개발", "DEV"), ("검증", "TEST"), ("운영", "PROD")],
    },
    "AX_RAG": {
        "name": "AX 전환·RAG 서비스 표준", "policy": "AX_RAG",
        "suites": [("기능 테스트", "FUNCTIONAL"), ("화면(E2E) 테스트", "UI"), ("LLM 답변 품질", "LLM"), ("RAG 검색·근거", "RAG"),
                   ("AI 보안(레드팀)", "SECURITY"), ("성능 테스트", "PERFORMANCE"), ("데이터 품질", "DATA")],
        "environments": [("개발", "DEV"), ("검증", "TEST"), ("스테이징", "STAGING"), ("운영", "PROD")],
    },
    "AI_AGENT": {
        "name": "AI Agent 업무 자동화 표준", "policy": "AX_RAG",
        "suites": [("기능 테스트", "FUNCTIONAL"), ("Agent 업무 시나리오", "AGENT"), ("LLM 답변 품질", "LLM"),
                   ("AI 보안(레드팀)", "SECURITY"), ("성능 테스트", "PERFORMANCE")],
        "environments": [("개발", "DEV"), ("검증", "TEST"), ("운영", "PROD")],
    },
    "DATA_MIGRATION": {
        "name": "데이터 통합·이관 표준", "policy": "GENERAL_SI",
        "suites": [("데이터 검증", "DATA"), ("이관 전후 정합성", "DATA"), ("기능 테스트", "FUNCTIONAL"), ("성능 테스트", "PERFORMANCE")],
        "environments": [("이관 원천", "TEST"), ("이관 대상", "STAGING"), ("운영", "PROD")],
    },
    "EMPTY": {"name": "빈 프로젝트(정책만)", "policy": None, "suites": [], "environments": []},
}

DEFAULT_BY_TYPE = {"SI": "SI_STANDARD", "CLOUD": "SI_STANDARD", "OPERATION": "SI_STANDARD", "DATA": "DATA_MIGRATION",
                   "AX": "AX_RAG", "RAG": "AX_RAG", "AGENT": "AI_AGENT"}


def describe() -> list[dict]:
    return [{"code": k, "name": v["name"], "policy": v["policy"], "suites": [s[0] for s in v["suites"]],
             "environments": [e[0] for e in v["environments"]]} for k, v in PROJECT_TEMPLATES.items()]


def apply_template(project_id: int, project_type: str, template_code: str | None, user_id: int) -> str:
    code = template_code or DEFAULT_BY_TYPE.get(project_type, "SI_STANDARD")
    tpl = PROJECT_TEMPLATES.get(code)
    if tpl is None:
        raise ValueError(f"알 수 없는 템플릿: {code}")
    policy_tpl = tpl["policy"] or ("GENERAL_SI" if project_type in ("SI", "DATA", "CLOUD", "OPERATION") else "AX_RAG")
    pid = policies.create_version(project_id, policies.template_definition(policy_tpl), user_id, f"템플릿 {tpl['name']} 적용")
    policies.approve(pid, user_id)
    now = db.utcnow()
    for name, ttype in tpl["suites"]:
        db.insert("test_suites", {"project_id": project_id, "name": name, "test_type": ttype,
                                  "description": f"템플릿 {tpl['name']}", "created_at": now, "updated_at": now})
    for name, etype in tpl["environments"]:
        db.insert("environments", {"project_id": project_id, "name": name, "environment_type": etype,
                                   "status": "ACTIVE", "created_at": now, "updated_at": now})
    audit.log("PROJECT_TEMPLATE_APPLY", "project", project_id, project_id, {"template": code})
    return code


def copy_from(source_id: int, target_id: int, user_id: int) -> dict:
    """원본 프로젝트의 활성 정책·요구사항·스위트·케이스를 복사한다."""
    src_policy = policies.active_policy(source_id)
    copied = {"policy": False, "requirements": 0, "suites": 0, "cases": 0}
    if src_policy:
        defn = {"policy_name": src_policy["policy_name"], "template_code": src_policy["template_code"],
                "na_redistribution": src_policy["na_redistribution"], "areas": src_policy["areas"],
                "metrics": src_policy["metrics"]}
        pid = policies.create_version(target_id, defn, user_id, f"프로젝트 #{source_id} 정책 v{src_policy['version']} 복제")
        policies.approve(pid, user_id)
        copied["policy"] = True
    now = db.utcnow()
    req_map = {}
    for r in db.query("SELECT * FROM requirements WHERE project_id = ? AND deleted_at IS NULL", [source_id]):
        req_map[r["id"]] = db.insert("requirements", {
            "project_id": target_id, "requirement_key": r["requirement_key"], "title": r["title"], "description": r["description"],
            "priority": r["priority"], "status": r["status"], "source_reference": r["source_reference"],
            "created_at": now, "updated_at": now})
        copied["requirements"] += 1
    for s in db.query("SELECT * FROM test_suites WHERE project_id = ? AND deleted_at IS NULL", [source_id]):
        sid = db.insert("test_suites", {"project_id": target_id, "name": s["name"], "test_type": s["test_type"],
                                        "description": s["description"], "created_at": now, "updated_at": now})
        copied["suites"] += 1
        for c in db.query("SELECT * FROM test_cases WHERE suite_id = ? AND deleted_at IS NULL", [s["id"]]):
            db.insert("test_cases", {
                "suite_id": sid, "case_key": c["case_key"], "title": c["title"], "precondition": c["precondition"],
                "steps_json": c["steps_json"], "input_data": c["input_data"], "expected_result": c["expected_result"],
                "priority": c["priority"], "mandatory": c["mandatory"], "automation_type": c["automation_type"],
                "external_key": c["external_key"], "requirement_id": req_map.get(c["requirement_id"]),
                "created_at": now, "updated_at": now})
            copied["cases"] += 1
    audit.log("PROJECT_COPY", "project", target_id, target_id, {"source": source_id, **copied})
    return copied
