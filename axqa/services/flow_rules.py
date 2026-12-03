"""업무 흐름도 → 검증 · 경로 탐색 · 통합테스트 체크리스트 생성 (순수 함수, ADR-0007).

흐름도 JSON
    {"lanes": [{"id": "L1", "name": "신청자"}],
     "nodes": [{"id": "n1", "type": "START|END|TASK|DECISION|SYSTEM|SCREEN", "label": "...", "lane": "L1",
                "x": 0, "y": 0, "screen_id": null, "description": ""}],
     "edges": [{"id": "e1", "from": "n1", "to": "n2", "label": "승인", "exception": false}]}

통합테스트 설계 기법
- 경로 커버리지: 시작 → 종료의 모든 단순 경로(반복 구간은 1회 통과까지)를 시나리오로 만든다. 경로가 너무 많으면(상한)
  분기 커버리지를 만족하는 경로만 남긴다.
- 분기 커버리지: 판단(DECISION)의 모든 나가는 조건을 최소 1회 확인한다.
- 연계 오류 추측: 시스템 연계(SYSTEM) 단계의 실패·지연·데이터 정합성, 담당자(lane)가 바뀌는 업무 이관 지점을 확인한다.
"""
from __future__ import annotations

from .checklist_rules import _adjust, risk_score

GENERATOR_VERSION = "integration-rules/1.0"
NODE_TYPES = {"START": "시작", "END": "종료", "TASK": "업무", "DECISION": "판단", "SYSTEM": "시스템 연계", "SCREEN": "화면"}
MAX_PATHS = 60
MAX_NODES = 300


def normalize(diagram: dict | None) -> dict:
    d = diagram if isinstance(diagram, dict) else {}
    lanes = [{"id": str(x.get("id")), "name": str(x.get("name") or "")[:50]} for x in (d.get("lanes") or []) if isinstance(x, dict) and x.get("id")]
    nodes = []
    for n in d.get("nodes") or []:
        if not isinstance(n, dict) or not n.get("id"):
            continue
        t = str(n.get("type") or "TASK").upper()
        nodes.append({"id": str(n["id"])[:40], "type": t if t in NODE_TYPES else "TASK", "label": str(n.get("label") or NODE_TYPES.get(t, ""))[:120],
                      "lane": str(n["lane"]) if n.get("lane") else None, "x": float(n.get("x") or 0), "y": float(n.get("y") or 0),
                      "screen_id": int(n["screen_id"]) if str(n.get("screen_id") or "").isdigit() else None,
                      "description": str(n.get("description") or "")[:1000]})
    ids = {n["id"] for n in nodes}
    edges = []
    for e in d.get("edges") or []:
        if not isinstance(e, dict) or e.get("from") not in ids or e.get("to") not in ids:
            continue
        edges.append({"id": str(e.get("id") or f"e{len(edges) + 1}")[:40], "from": str(e["from"]), "to": str(e["to"]),
                      "label": str(e.get("label") or "")[:80], "exception": bool(e.get("exception"))})
    return {"lanes": lanes, "nodes": nodes[:MAX_NODES], "edges": edges}


def validate(d: dict) -> list[dict]:
    """[{level: ERROR|WARN, node?, message}] — ERROR 가 있으면 체크리스트를 만들지 않는다."""
    issues: list[dict] = []
    nodes = {n["id"]: n for n in d["nodes"]}
    out: dict[str, list] = {i: [] for i in nodes}
    inc: dict[str, list] = {i: [] for i in nodes}
    for e in d["edges"]:
        out[e["from"]].append(e)
        inc[e["to"]].append(e)
    starts = [n for n in d["nodes"] if n["type"] == "START"]
    ends = [n for n in d["nodes"] if n["type"] == "END"]
    if not starts:
        issues.append({"level": "ERROR", "message": "시작 단계가 없습니다."})
    if not ends:
        issues.append({"level": "ERROR", "message": "종료 단계가 없습니다."})
    for n in d["nodes"]:
        label = n["label"] or n["id"]
        if n["type"] == "START" and inc[n["id"]]:
            issues.append({"level": "WARN", "node": n["id"], "message": f"시작 '{label}' 으로 들어오는 연결이 있습니다."})
        if n["type"] == "END" and out[n["id"]]:
            issues.append({"level": "ERROR", "node": n["id"], "message": f"종료 '{label}' 에서 나가는 연결이 있습니다."})
        if n["type"] != "END" and not out[n["id"]]:
            issues.append({"level": "ERROR", "node": n["id"], "message": f"'{label}' 다음 단계가 없습니다(종료로 연결하세요)."})
        if n["type"] == "DECISION":
            if len(out[n["id"]]) < 2:
                issues.append({"level": "ERROR", "node": n["id"], "message": f"판단 '{label}' 은 나가는 조건이 2개 이상이어야 합니다."})
            if any(not e["label"] for e in out[n["id"]]):
                issues.append({"level": "WARN", "node": n["id"], "message": f"판단 '{label}' 의 조건 이름(예/아니오 등)이 비어 있습니다."})
        elif n["type"] not in ("END", "DECISION") and len(out[n["id"]]) > 1 and not all(e["exception"] or e["label"] for e in out[n["id"]]):
            issues.append({"level": "WARN", "node": n["id"], "message": f"'{label}' 에서 여러 갈래로 나갑니다. 판단 단계를 쓰거나 조건 이름을 적으세요."})
        if n["type"] != "START" and not inc[n["id"]]:
            issues.append({"level": "WARN", "node": n["id"], "message": f"'{label}' 으로 들어오는 연결이 없습니다."})
    # 도달 가능성
    seen, stack = set(), [s["id"] for s in starts]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(e["to"] for e in out.get(cur, []))
    for n in d["nodes"]:
        if starts and n["id"] not in seen:
            issues.append({"level": "ERROR", "node": n["id"], "message": f"'{n['label'] or n['id']}' 은 시작에서 도달할 수 없습니다."})
    # 종료 도달 가능성(역방향)
    rev_seen, stack = set(), [e["id"] for e in ends]
    while stack:
        cur = stack.pop()
        if cur in rev_seen:
            continue
        rev_seen.add(cur)
        stack.extend(e["from"] for e in inc.get(cur, []))
    for n in d["nodes"]:
        if ends and n["id"] in seen and n["id"] not in rev_seen:
            issues.append({"level": "ERROR", "node": n["id"], "message": f"'{n['label'] or n['id']}' 에서 종료에 도달할 수 없습니다(무한 반복)."})
    return issues


def enumerate_paths(d: dict, limit: int = MAX_PATHS) -> tuple[list[list[dict]], bool]:
    """시작→종료 경로 목록(간선 목록). 같은 간선은 한 경로에서 한 번만 지난다(반복 구간 1회). (paths, truncated)"""
    out: dict[str, list] = {}
    for e in d["edges"]:
        out.setdefault(e["from"], []).append(e)
    nodes = {n["id"]: n for n in d["nodes"]}
    paths: list[list[dict]] = []
    truncated = False
    hard_cap = limit * 20

    def dfs(node_id, path, used, visits):
        nonlocal truncated
        if len(paths) >= hard_cap:
            truncated = True
            return
        if nodes[node_id]["type"] == "END":
            paths.append(list(path))
            return
        for e in out.get(node_id, []):
            # 반복 구간은 한 번만 되돌아간다: 간선은 최대 2회, 단계는 최대 2회 방문
            if used.get(e["id"], 0) >= 2 or visits.get(e["to"], 0) >= 2:
                continue
            used[e["id"]] = used.get(e["id"], 0) + 1
            visits[e["to"]] = visits.get(e["to"], 0) + 1
            path.append(e)
            dfs(e["to"], path, used, visits)
            path.pop()
            used[e["id"]] -= 1
            visits[e["to"]] -= 1

    for s in [n for n in d["nodes"] if n["type"] == "START"]:
        dfs(s["id"], [], {}, {s["id"]: 1})
    paths.sort(key=lambda p: path_rank(d, p))
    if len(paths) > limit:
        truncated = True
        # 분기(간선) 커버리지를 만족하는 경로를 우선 선택(탐욕법) 후 남는 자리는 짧은 경로로 채운다
        chosen, covered = [], set()
        all_edges = {e["id"] for p in paths for e in p}
        while covered != all_edges and len(chosen) < limit:
            best = max(paths, key=lambda p: len({e["id"] for e in p} - covered))
            gain = {e["id"] for e in best} - covered
            if not gain:
                break
            chosen.append(best)
            covered |= gain
        for p in paths:
            if len(chosen) >= limit:
                break
            if p not in chosen:
                chosen.append(p)
        paths = sorted(chosen, key=lambda p: path_rank(d, p))
    return paths, truncated


NEGATIVE_END = ("반려", "취소", "실패", "오류", "거절", "중단", "보류", "불가", "기각", "철회", "reject", "cancel", "fail", "error")


def is_exception_path(d: dict, path: list[dict]) -> bool:
    end = next((n for n in d["nodes"] if path and n["id"] == path[-1]["to"]), None)
    return any(e["exception"] for e in path) or bool(end and any(w in end["label"].lower() for w in NEGATIVE_END))


def path_rank(d: dict, path: list[dict]) -> tuple:
    """정렬 기준: 정상 → 반복 없음 → 길이가 긴(업무 단계를 많이 거치는) 경로 순."""
    stops = [e["to"] for e in path]
    loops = len(stops) - len(set(stops))
    return (is_exception_path(d, path), loops > 0, -len(path))


def _lane_name(d: dict, lane_id) -> str:
    for ln in d["lanes"]:
        if ln["id"] == lane_id:
            return ln["name"]
    return ""


def describe_path(d: dict, path: list[dict]) -> tuple[str, str]:
    """경로 → (요약, 단계별 절차)."""
    nodes = {n["id"]: n for n in d["nodes"]}
    if not path:
        return "", ""
    seq = [nodes[path[0]["from"]]] + [nodes[e["to"]] for e in path]
    summary_parts, steps = [], []
    step_no = 0
    for i, n in enumerate(seq):
        if n["type"] == "START":
            continue
        name = n["label"] or NODE_TYPES[n["type"]]
        actor = _lane_name(d, n["lane"])
        who = f"[{actor}] " if actor else ""
        if n["type"] == "DECISION":
            chosen = path[i]["label"] if i < len(path) and path[i]["label"] else "?"
            summary_parts.append(f"{name}({chosen})")
            step_no += 1
            steps.append(f"{step_no}. {who}(판단) {name}: {chosen}")
            continue
        summary_parts.append(name)
        if n["type"] == "END":
            steps.append(f"→ 종료: {name}")
            continue
        step_no += 1
        kind = {"SYSTEM": "(연계) ", "SCREEN": "(화면) "}.get(n["type"], "")
        steps.append(f"{step_no}. {who}{kind}{name}")
    return " → ".join(summary_parts), "\n".join(steps)


def generate_integration_checklist(flow: dict, diagram: dict, screens: dict[int, dict] | None = None) -> tuple[list[dict], list[str]]:
    """흐름 → (체크 항목 목록, 안내 메시지). flow: business_flows 행. screens: id → ui_screens 행."""
    d = normalize(diagram)
    issues = validate(d)
    notes: list[str] = []
    risk = risk_score(flow.get("importance"), flow.get("change_frequency"))
    items: list[dict] = []
    nodes = {n["id"]: n for n in d["nodes"]}

    def add(category, target, check, steps, data, expected, priority, precondition=None):
        items.append({"category": category, "target": target, "check_item": check, "steps": steps, "test_data": data,
                      "expected_result": expected, "priority": _adjust(priority, risk), "precondition": precondition})

    paths, truncated = enumerate_paths(d)
    if truncated:
        notes.append(f"경로가 많아 분기 커버리지를 만족하는 {len(paths)}개 경로만 시나리오로 만들었습니다.")
    start_label = next((n["label"] for n in d["nodes"] if n["type"] == "START"), "시작")
    main_done = False
    for idx, path in enumerate(paths, 1):
        summary, steps = describe_path(d, path)
        has_exc = is_exception_path(d, path)
        end = nodes[path[-1]["to"]] if path else None
        decisions = [f"{nodes[e['from']]['label']}={e['label']}" for e in path if nodes[e["from"]]["type"] == "DECISION" and e["label"]]
        if has_exc:
            cat, pri = "시나리오(예외 흐름)", "MEDIUM"
        elif not main_done:
            cat, pri, main_done = "시나리오(정상 흐름)", "HIGH", True
        else:
            cat, pri = "시나리오(대체 흐름)", "MEDIUM"
        add(cat, flow.get("name"), f"경로 {idx}: {summary}", steps,
            ("분기 조건: " + ", ".join(decisions)) if decisions else "정상 업무 데이터",
            f"'{end['label'] if end else ''}' 상태로 종료, 단계별 처리 결과·이력·알림이 설계와 일치", pri,
            precondition=f"'{start_label}' 조건 충족, 각 단계 담당자 계정 준비")
    for n in d["nodes"]:
        if n["type"] != "DECISION":
            continue
        for e in [x for x in d["edges"] if x["from"] == n["id"]]:
            to = nodes[e["to"]]
            add("분기 조건", n["label"], f"'{n['label']}' 이(가) '{e['label'] or '(조건 미기재)'}' 일 때 '{to['label']}' 으로 진행",
                None, f"조건 '{e['label']}' 을 만족하는 데이터", f"'{to['label']}' 단계로만 진행(다른 분기로 가지 않음)",
                "MEDIUM" if e["exception"] else "HIGH")
        add("분기 조건", n["label"], f"'{n['label']}' 조건 경계값·누락 데이터", None, "조건 경계값, 필수 판단 값 누락",
            "정의된 분기 중 하나로 처리되거나 오류 안내(멈춤·잘못된 분기 없음)", "MEDIUM")
    for n in d["nodes"]:
        if n["type"] == "SYSTEM":
            add("시스템 연계", n["label"], f"'{n['label']}' 정상 송수신", None, "정상 요청 데이터",
                "응답 수신, 송신·수신 건수·금액 등 데이터 정합성 일치, 연계 이력 기록", "HIGH")
            add("시스템 연계", n["label"], f"'{n['label']}' 연계 실패·시간 초과", None, "상대 시스템 중지 또는 지연",
                "재시도 또는 오류 안내, 업무 데이터 불일치·중복 처리 없음, 장애 알림", "HIGH")
            add("시스템 연계", n["label"], f"'{n['label']}' 비정상 응답(형식 오류·필수값 누락)", None, "형식 오류 응답",
                "오류로 기록하고 후속 단계를 진행하지 않음", "MEDIUM")
        elif n["type"] == "SCREEN":
            scr = (screens or {}).get(n.get("screen_id") or -1)
            name = f"{scr['screen_code']} {scr['name']}" if scr else n["label"]
            add("화면 연계", name, f"'{name}' 화면에 이전 단계 데이터 전달·표시", None, "이전 단계에서 입력한 데이터",
                "이전 단계 값이 그대로 표시되고, 이 화면의 결과가 다음 단계로 전달", "MEDIUM")
    for e in d["edges"]:
        a, b = nodes[e["from"]], nodes[e["to"]]
        if a["lane"] and b["lane"] and a["lane"] != b["lane"] and a["type"] != "START":
            la, lb = _lane_name(d, a["lane"]), _lane_name(d, b["lane"])
            add("업무 이관", f"{la} → {lb}", f"'{a['label']}' 후 '{lb}' 에게 '{b['label']}' 업무 이관", None, "담당자별 계정",
                f"'{lb}' 업무 목록에 표시·알림, 권한 있는 담당자만 처리 가능, 이관 데이터 누락 없음", "HIGH")
    for n in d["nodes"]:
        if n["type"] == "END":
            add("종료 상태", n["label"], f"'{n['label']}' 종료 후 최종 상태·이력", None, "해당 경로 완료 데이터",
                "최종 상태값·처리 이력·감사 로그 저장, 재처리 시 중복 반영 없음", "MEDIUM")
    add("동시 처리", flow.get("name"), "같은 건을 두 담당자가 동시에 처리", None, "동일 건, 2개 세션",
        "한 건만 반영되고 다른 처리자에게 안내(데이터 충돌 없음)", "MEDIUM")
    for seq, it in enumerate(items, 1):
        it["seq"] = seq
    return items, notes + [i["message"] for i in issues if i["level"] == "WARN"]
