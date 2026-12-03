"""화면 모델 → 단위테스트 체크리스트 생성 규칙 (Tosca 의 테스트 케이스 설계를 대체하는 자체 기능, ADR-0007).

입력은 화면 1개와 항목 목록(dict)이고, 출력은 체크 항목 dict 목록이다. DB 를 쓰지 않는 순수 함수라 규칙을 단위 테스트로
그대로 검증할 수 있다. 같은 화면 모델에서는 항상 같은 결과가 나온다(재현 가능, AI 미사용).

테스트 데이터 설계 기법
- 경계값 분석: 최소/최대 길이·값의 경계(min-1, min, max, max+1)
- 동등 분할: 형식(이메일·전화·날짜 등)의 유효/무효 대표값, 선택 목록의 각 값
- 오류 추측: 필수 누락, 공백만 입력, 스크립트·SQL 문자열, 중복 클릭 등 경험적으로 결함이 많은 입력

우선순위(위험 기반): 항목 성격으로 기본 우선순위를 정하고, 화면의 위험도(업무 중요도 × 변경 빈도, 1~25)가
15 이상이면 한 단계 올리고 5 이하이면 한 단계 내린다.
"""
from __future__ import annotations

import json
import re

GENERATOR_VERSION = "unit-rules/1.0"

ELEMENT_TYPES = {
    "TEXT": "텍스트", "TEXTAREA": "여러 줄 텍스트", "NUMBER": "숫자", "DATE": "날짜", "EMAIL": "이메일", "PHONE": "전화번호",
    "PASSWORD": "비밀번호", "SELECT": "선택 목록", "RADIO": "라디오", "CHECKBOX": "체크박스", "FILE": "파일 첨부",
    "BUTTON": "버튼", "GRID": "목록(그리드)", "LABEL": "표시 항목",
}
FORMATS = {"EMAIL": "이메일", "PHONE": "전화번호", "DATE": "날짜(YYYY-MM-DD)", "BIZNO": "사업자등록번호", "RRN": "주민등록번호",
           "URL": "URL", "REGEX": "정규식"}
ACTIONS = {"SAVE": "저장/등록", "SEARCH": "조회", "DELETE": "삭제", "CANCEL": "취소/닫기", "EXCEL": "엑셀 다운로드",
           "PRINT": "출력", "APPROVE": "승인/결재", "CUSTOM": "기타"}
SCREEN_TYPES = {"FORM": "입력", "LIST": "목록/조회", "DETAIL": "상세", "POPUP": "팝업", "DASHBOARD": "현황"}
PRIORITY_ORDER = ["LOW", "MEDIUM", "HIGH"]

FORMAT_SAMPLES = {
    "EMAIL": ("hong@example.com", ["hong@", "hong.example.com", "hong @example.com"]),
    "PHONE": ("010-1234-5678", ["010-12-5678", "02-1234-56789a", "0101234"]),
    "DATE": ("2026-02-28", ["2026-02-30", "2026/13/01", "20260228x"]),
    "BIZNO": ("220-81-62517", ["220-81-62518(검증번호 오류)", "123-45-678", "abc-de-fghij"]),
    "URL": ("https://www.example.go.kr", ["www example", "htp://x", "javascript:alert(1)"]),
}
TYPE_FORMAT = {"EMAIL": "EMAIL", "PHONE": "PHONE", "DATE": "DATE"}
FREE_TEXT = {"TEXT", "TEXTAREA"}
TEXT_LIKE = {"TEXT", "TEXTAREA", "EMAIL", "PHONE", "PASSWORD"}


def risk_score(importance, frequency) -> int:
    return max(1, min(5, int(importance or 3))) * max(1, min(5, int(frequency or 3)))


def _adjust(priority: str, risk: int) -> str:
    i = PRIORITY_ORDER.index(priority)
    if risk >= 15:
        i = min(i + 1, 2)
    elif risk <= 5:
        i = max(i - 1, 0)
    return PRIORITY_ORDER[i]


def _sample(n: int) -> str:
    if n <= 0:
        return "(빈 값)"
    body = "가" * min(n, 12)
    return f"{n}자 문자열 (예: {body}{'…' if n > 12 else ''})"


def _num(v) -> str:
    if v is None:
        return ""
    return str(int(v)) if float(v).is_integer() else str(v)


def _options(el: dict) -> list[str]:
    raw = el.get("options_json") if "options_json" in el else el.get("options")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or "[]")
        except ValueError:
            raw = [x.strip() for x in raw.split(",") if x.strip()]
    return [str(x) for x in (raw or [])]


class _Builder:
    def __init__(self, screen: dict):
        self.screen = screen
        self.risk = risk_score(screen.get("importance"), screen.get("change_frequency"))
        self.items: list[dict] = []

    def add(self, category, target, check, data, expected, priority="MEDIUM", precondition=None, steps=None):
        self.items.append({
            "category": category, "target": target, "check_item": check, "test_data": data,
            "expected_result": expected, "priority": _adjust(priority, self.risk),
            "precondition": precondition, "steps": steps,
        })


def generate_unit_checklist(screen: dict, elements: list[dict]) -> list[dict]:
    """화면·항목 → 체크 항목 목록. 각 항목: category, target, check_item, test_data, expected_result, priority."""
    b = _Builder(screen)
    name = screen.get("name") or screen.get("screen_code")
    stype = screen.get("screen_type") or "FORM"
    # ---- 화면 공통 ----
    b.add("화면 공통", name, "권한이 있는 사용자로 화면 진입", "권한 보유 계정", "화면이 오류 없이 표시되고 초기값·기본 포커스가 설계와 일치", "HIGH")
    b.add("화면 공통", name, "권한이 없는 사용자의 화면 접근 차단(메뉴 미표시·URL 직접 접근 포함)", "권한 미보유 계정, 화면 URL 직접 입력",
          "접근 거부 안내, 데이터 미노출", "HIGH")
    b.add("화면 공통", name, "입력 항목 탭(Tab) 이동 순서", "Tab 키 반복", "화면 배치 순서대로 이동, 읽기 전용 항목은 건너뜀", "LOW")
    b.add("화면 공통", name, "오류 메시지 표시 위치·문구", "잘못된 값 입력", "해당 항목 옆/상단에 구체적인 안내 문구 표시, 기존 입력값 유지", "MEDIUM")
    b.add("화면 공통", name, "세션 만료 후 동작", "세션 만료 후 버튼 클릭", "로그인 화면으로 이동하고 입력 중 데이터가 저장되지 않음", "MEDIUM")
    if stype == "LIST":
        b.add("화면 공통", name, "검색 조건 초기화", "조건 입력 후 초기화", "모든 조건이 기본값으로 돌아감", "LOW")
    if stype == "POPUP":
        b.add("화면 공통", name, "팝업 닫기 후 부모 화면 반영", "선택 후 닫기", "선택값이 부모 화면에 전달되고 팝업만 닫힘", "MEDIUM")

    dates = []
    for el in sorted(elements, key=lambda e: (e.get("sort") or 0, e.get("id") or 0)):
        t = (el.get("element_type") or "TEXT").upper()
        label = el.get("label") or el.get("element_key")
        target = f"{label}({el.get('element_key')})" if el.get("element_key") else label
        fmt = (el.get("format") or TYPE_FORMAT.get(t) or "").upper()
        if t == "LABEL":
            b.add("표시", target, "표시 값·형식 확인", "조회 데이터", f"'{label}' 값이 설계 형식대로 표시", "LOW")
            continue
        if el.get("readonly"):
            b.add("읽기 전용", target, "수정 불가 확인", "값 변경 시도", "입력·변경할 수 없음(서버 전송 시에도 변경되지 않음)", "MEDIUM")
            continue
        if el.get("default_value") not in (None, ""):
            b.add("초기값", target, "화면 진입 시 초기값", "-", f"'{el['default_value']}' 표시", "LOW")
        if t == "BUTTON":
            _button(b, el, target)
            continue
        if t == "GRID":
            _grid(b, el, target)
            continue
        if el.get("required"):
            b.add("필수 입력", target, "필수 항목 미입력 시 저장 차단", "(빈 값)", f"'{label}' 필수 입력 안내, 저장되지 않음", "HIGH")
            if t in TEXT_LIKE or t == "NUMBER":
                b.add("필수 입력", target, "공백만 입력", "공백 3자", "빈 값과 동일하게 차단(앞뒤 공백 제거)", "MEDIUM")
        if t in TEXT_LIKE:
            mn, mx = el.get("min_length"), el.get("max_length")
            if mx:
                b.add("길이(경계값)", target, f"최대 길이 {mx}자 입력", _sample(int(mx)), "정상 저장, 잘림 없이 표시", "MEDIUM")
                b.add("길이(경계값)", target, f"최대 길이 초과({int(mx) + 1}자) 입력", _sample(int(mx) + 1),
                      f"{mx}자 초과 입력 차단 또는 안내(서버에서도 거부)", "HIGH")
            if mn and int(mn) > 0:
                b.add("길이(경계값)", target, f"최소 길이 {mn}자 입력", _sample(int(mn)), "정상 처리", "MEDIUM")
                b.add("길이(경계값)", target, f"최소 길이 미만({int(mn) - 1}자) 입력", _sample(int(mn) - 1), f"최소 {mn}자 안내, 저장 불가", "MEDIUM")
            if t in FREE_TEXT:
                b.add("보안 입력", target, "스크립트 문자열 입력(XSS)", "<script>alert(1)</script>",
                      "문자 그대로 저장·표시되고 스크립트가 실행되지 않음", "HIGH")
                b.add("보안 입력", target, "SQL 특수문자 입력", "' OR '1'='1 --", "일반 문자로 처리, 오류·데이터 노출 없음", "HIGH")
                b.add("특수 입력", target, "한글·영문·숫자·특수문자 혼합, 이모지", "홍길동 Hong-01 !@# 😀", "깨짐 없이 저장·표시(허용하지 않으면 안내)", "LOW")
            if t == "PASSWORD":
                b.add("보안 입력", target, "입력값 마스킹 표시", "Secret!234", "화면에 ● 로 표시, 화면 소스·로그에 평문 미노출", "HIGH")
                b.add("보안 입력", target, "비밀번호 규칙 위반", "1234", "복잡도 규칙 안내, 저장 불가", "HIGH")
        if fmt in FORMAT_SAMPLES:
            good, bads = FORMAT_SAMPLES[fmt]
            b.add("형식(동등분할)", target, f"{FORMATS[fmt]} 유효 형식", good, "정상 처리", "MEDIUM")
            b.add("형식(동등분할)", target, f"{FORMATS[fmt]} 무효 형식", " / ".join(bads), f"{FORMATS[fmt]} 형식 오류 안내, 저장 불가", "HIGH")
        elif fmt == "RRN":
            b.add("개인정보", target, "주민등록번호 마스킹 표시·암호화 저장", "900101-1234567", "뒷자리 마스킹 표시, DB 암호화 저장, 로그 미기록", "HIGH")
            b.add("형식(동등분할)", target, "주민등록번호 무효 형식", "900101-123 / 901301-1234567", "형식 오류 안내", "HIGH")
        elif fmt == "REGEX" and el.get("pattern"):
            b.add("형식(동등분할)", target, f"정규식 {el['pattern']} 일치 값", "패턴에 맞는 값", "정상 처리", "MEDIUM")
            b.add("형식(동등분할)", target, f"정규식 {el['pattern']} 불일치 값", "패턴에 맞지 않는 값", "형식 오류 안내, 저장 불가", "MEDIUM")
        if t == "NUMBER":
            mn, mx = el.get("min_value"), el.get("max_value")
            if mn is not None:
                step = 1 if float(mn).is_integer() else 0.1
                b.add("값 범위(경계값)", target, f"최솟값 {_num(mn)} 입력", _num(mn), "정상 처리", "MEDIUM")
                b.add("값 범위(경계값)", target, f"최솟값 미만 입력", _num(round(mn - step, 4)), f"{_num(mn)} 이상 입력 안내", "HIGH")
            if mx is not None:
                step = 1 if float(mx).is_integer() else 0.1
                b.add("값 범위(경계값)", target, f"최댓값 {_num(mx)} 입력", _num(mx), "정상 처리", "MEDIUM")
                b.add("값 범위(경계값)", target, f"최댓값 초과 입력", _num(round(mx + step, 4)), f"{_num(mx)} 이하 입력 안내", "HIGH")
            if mn is None or mn >= 0:
                b.add("값 범위(경계값)", target, "음수 입력", "-1", "음수 입력 차단 또는 안내", "MEDIUM")
            b.add("형식(동등분할)", target, "숫자가 아닌 문자 입력", "abc / 1,2,3a / 1e5", "숫자만 입력 가능 안내", "MEDIUM")
            b.add("표시", target, "천 단위 구분 표시", "1234567", "설계 형식(예: 1,234,567)대로 표시, 저장값은 숫자", "LOW")
        if t == "DATE":
            dates.append(el)
            b.add("형식(동등분할)", target, "달력 선택 입력", "달력에서 날짜 선택", "YYYY-MM-DD 형식으로 입력", "LOW")
            b.add("값 범위(경계값)", target, "윤년·월말 날짜", "2028-02-29 / 2027-02-29", "유효 날짜만 허용", "MEDIUM")
        if t in ("SELECT", "RADIO"):
            opts = _options(el)
            if opts:
                b.add("선택 값(동등분할)", target, f"선택 가능한 값 {len(opts)}개 각각 선택·저장", ", ".join(opts[:20]),
                      "각 값이 정상 저장되고 다시 조회 시 동일하게 표시", "MEDIUM")
            b.add("선택 값(동등분할)", target, "목록에 없는 값 전송(개발자 도구 등으로 변조)", "임의 코드값", "서버에서 거부", "HIGH")
        if t == "CHECKBOX":
            b.add("선택 값(동등분할)", target, "선택/해제 각각 저장", "선택 / 해제", "상태가 그대로 저장·표시", "MEDIUM")
        if t == "FILE":
            exts = _options(el)
            if exts:
                b.add("파일", target, "허용 확장자 첨부", ", ".join(exts), "정상 첨부", "MEDIUM")
            b.add("파일", target, "허용되지 않은 확장자 첨부", "test.exe / test.jsp / test.html", "첨부 거부 안내", "HIGH")
            if el.get("max_value"):
                b.add("파일", target, f"최대 용량 {_num(el['max_value'])}MB 초과 첨부", f"{_num(el['max_value'] + 1)}MB 파일",
                      "용량 초과 안내, 업로드 안 됨", "HIGH")
            b.add("파일", target, "한글·공백·특수문자 파일명", "보고서 (최종)#1.hwp", "파일명 깨짐 없이 저장·다운로드", "LOW")
            b.add("파일", target, "확장자 위장 파일(내용과 확장자 불일치)", "실행 파일을 .pdf 로 변경", "업로드 차단 또는 안전하게 처리", "MEDIUM")
    # ---- 항목 간 규칙 ----
    if len(dates) >= 2:
        start = next((d for d in dates if re.search(r"start|from|begin|시작|부터", f"{d.get('element_key')} {d.get('label')}", re.I)), dates[0])
        end = next((d for d in dates if d is not start and re.search(r"end|to|until|종료|까지", f"{d.get('element_key')} {d.get('label')}", re.I)),
                   dates[1] if dates[1] is not start else dates[0])
        b.add("항목 간 검증", f"{start.get('label')} ~ {end.get('label')}", "시작일이 종료일보다 늦은 경우", "시작 2026-12-31, 종료 2026-01-01",
              "기간 오류 안내, 저장/조회 불가", "HIGH")
        b.add("항목 간 검증", f"{start.get('label')} ~ {end.get('label')}", "시작일 = 종료일", "시작 2026-06-01, 종료 2026-06-01", "정상 처리", "MEDIUM")
    for seq, item in enumerate(b.items, 1):
        item["seq"] = seq
    return b.items


def _button(b: _Builder, el: dict, target: str) -> None:
    action = (el.get("action") or "CUSTOM").upper()
    label = el.get("label")
    if action == "SAVE":
        b.add("버튼 동작", target, "필수 항목 입력 후 저장", "유효한 전체 입력값", "저장 완료 안내, 목록·상세에 반영, 등록자·일시 기록", "HIGH")
        b.add("버튼 동작", target, "저장 버튼 연속 클릭(중복 처리)", "빠르게 2회 이상 클릭", "1건만 저장(중복 등록 없음)", "HIGH")
        b.add("버튼 동작", target, "저장 권한이 없는 사용자", "조회 권한만 있는 계정", "버튼 비활성 또는 서버에서 거부", "HIGH")
    elif action == "SEARCH":
        b.add("버튼 동작", target, "조건 입력 후 조회", "조건별 대표값", "조건에 맞는 결과만 표시, 건수 일치", "HIGH")
        b.add("버튼 동작", target, "결과가 없는 조건 조회", "존재하지 않는 값", "'조회 결과가 없습니다' 안내", "MEDIUM")
        b.add("버튼 동작", target, "조건 없이 조회(전체)", "(빈 조건)", "기본 정렬로 전체 또는 기본 기간 결과 표시, 응답 지연 없음", "MEDIUM")
    elif action == "DELETE":
        b.add("버튼 동작", target, "삭제 확인창에서 확인", "삭제 대상 1건", "삭제 후 목록에서 제거, 이력 기록", "HIGH")
        b.add("버튼 동작", target, "삭제 확인창에서 취소", "삭제 대상 1건", "삭제되지 않음", "MEDIUM")
        b.add("버튼 동작", target, "다른 사용자 데이터 삭제 시도", "타인 데이터 ID", "권한 없음 안내, 삭제되지 않음", "HIGH")
    elif action == "CANCEL":
        b.add("버튼 동작", target, "입력 중 취소", "일부 입력 후 클릭", "저장되지 않고 이전 화면 또는 초기 상태로 이동", "MEDIUM")
    elif action == "EXCEL":
        b.add("버튼 동작", target, "엑셀 다운로드 내용 확인", "조회 결과 상태에서 클릭", "화면 조회 결과와 건수·값 일치, 개인정보 마스킹 정책 준수", "MEDIUM")
    elif action == "PRINT":
        b.add("버튼 동작", target, "출력 미리보기·인쇄", "조회 결과 상태에서 클릭", "출력물 양식·값이 화면과 일치", "LOW")
    elif action == "APPROVE":
        b.add("버튼 동작", target, "승인 처리", "결재 대기 건", "상태가 승인으로 변경, 다음 결재자에게 알림", "HIGH")
        b.add("버튼 동작", target, "결재 권한 없는 사용자의 승인 시도", "일반 사용자", "거부, 상태 변경 없음", "HIGH")
    else:
        b.add("버튼 동작", target, f"'{label}' 클릭 시 동작", "-", "설계된 동작 수행", "MEDIUM")


def _grid(b: _Builder, el: dict, target: str) -> None:
    cols = _options(el)
    b.add("목록", target, "조회 결과 컬럼·순서·형식", ", ".join(cols[:30]) or "설계 컬럼", "설계와 동일한 컬럼·정렬·표시 형식", "MEDIUM")
    b.add("목록", target, "0건 조회", "결과 없는 조건", "'데이터가 없습니다' 안내", "MEDIUM")
    b.add("목록", target, "페이지 이동·건수 표시", "2페이지 이상 데이터", "페이지별 건수·전체 건수 정확, 중복·누락 없음", "MEDIUM")
    b.add("목록", target, "컬럼 정렬", "정렬 가능한 컬럼 클릭", "오름/내림차순 정상 정렬", "LOW")
    b.add("목록", target, "대량 데이터 조회 응답", "1,000건 이상", "설계 응답시간 이내 표시", "MEDIUM")


# ---------------------------------------------------------------------------
# HTML 화면 스캔 (Tosca XScan 대체): 저장한 화면 HTML 에서 입력 항목을 자동 추출한다.
from html.parser import HTMLParser  # noqa: E402

_ACTION_WORDS = [("SAVE", r"저장|등록|save|submit|확인|신청"), ("SEARCH", r"조회|검색|search|find"), ("DELETE", r"삭제|delete|remove"),
                 ("CANCEL", r"취소|닫기|cancel|close|이전"), ("EXCEL", r"엑셀|excel|xlsx|다운로드"), ("PRINT", r"출력|인쇄|print"),
                 ("APPROVE", r"승인|결재|approve")]
_INPUT_TYPES = {"text": "TEXT", "search": "TEXT", "email": "EMAIL", "tel": "PHONE", "number": "NUMBER", "date": "DATE",
                "password": "PASSWORD", "file": "FILE", "checkbox": "CHECKBOX", "radio": "RADIO", "url": "TEXT",
                "submit": "BUTTON", "button": "BUTTON", "reset": "BUTTON", "datetime-local": "DATE", "month": "DATE"}


def guess_action(text: str) -> str:
    for code, pattern in _ACTION_WORDS:
        if re.search(pattern, text or "", re.I):
            return code
    return "CUSTOM"


class _Scan(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.fields: list[dict] = []
        self.labels: dict[str, str] = {}
        self.title = ""
        self._label_for = None
        self._label_text: list[str] = []
        self._in_title = False
        self._select = None
        self._option = False
        self._button = None
        self._table = None
        self._th = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag == "label":
            self._label_for, self._label_text = a.get("for"), []
        elif tag in ("input", "textarea", "select"):
            itype = (a.get("type") or "text").lower() if tag == "input" else tag
            if itype == "hidden" or itype == "image":
                return
            field = {"tag": tag, "attrs": a, "type": "TEXTAREA" if tag == "textarea" else "SELECT" if tag == "select"
                     else _INPUT_TYPES.get(itype, "TEXT"), "options": [], "text": ""}
            self.fields.append(field)
            if tag == "select":
                self._select = field
            if field["type"] == "BUTTON":
                field["text"] = a.get("value") or itype
        elif tag == "option" and self._select is not None:
            self._option = True
            self._select["options"].append(a.get("value") or "")
            self._select.setdefault("_opt_text", []).append("")
        elif tag == "button":
            self._button = {"tag": "button", "attrs": a, "type": "BUTTON", "options": [], "text": ""}
            self.fields.append(self._button)
        elif tag == "table":
            self._table = {"tag": "table", "attrs": a, "type": "GRID", "options": [], "text": ""}
            self.fields.append(self._table)
        elif tag == "th" and self._table is not None:
            self._th = True
            self._table["options"].append("")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "label":
            text = " ".join("".join(self._label_text).split())
            if self._label_for:
                self.labels[self._label_for] = text
            elif self.fields and not self.fields[-1].get("label"):
                self.fields[-1]["label"] = text  # <label>이름 <input></label> 형태
            self._label_for = None
        elif tag == "select":
            self._select = None
        elif tag == "option":
            self._option = False
        elif tag == "button":
            self._button = None
        elif tag == "table":
            self._table = None
        elif tag == "th":
            self._th = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._label_for is not None or self._label_text is not None:
            self._label_text.append(data)
        if self._option and self._select is not None:
            self._select["_opt_text"][-1] += data
        if self._button is not None:
            self._button["text"] += data
        if self._th and self._table is not None:
            self._table["options"][-1] += data.strip()


def _key(text: str, idx: int) -> str:
    k = re.sub(r"[^A-Za-z0-9_]+", "_", text or "").strip("_").lower()
    return k[:60] or f"item_{idx}"


def scan_html(source: str) -> dict:
    """HTML → {"title", "elements": [...]} (ui_elements 형식). 라디오는 name 으로 묶는다."""
    p = _Scan()
    p.feed(source or "")
    out: list[dict] = []
    radios: dict[str, dict] = {}
    for idx, f in enumerate(p.fields, 1):
        a = f["attrs"]
        ident = a.get("id") or ""
        name = a.get("name") or ""
        text = " ".join((f.get("text") or "").split())
        label = (p.labels.get(ident) if ident else None) or f.get("label") or a.get("aria-label") or a.get("title") \
            or a.get("placeholder") or text or name or ident or f"항목{idx}"
        selector = f"#{ident}" if ident and re.match(r"^[A-Za-z][\w-]*$", ident) else (f"[name=\"{name}\"]" if name else None)
        if f["type"] == "BUTTON" and not selector:
            selector = f"{f['tag']}:has-text(\"{text}\")" if text else None
        el = {"element_key": _key(name or ident or a.get("aria-label") or "", idx), "label": label[:100], "element_type": f["type"],
              "required": 1 if "required" in a or a.get("aria-required") == "true" else 0,
              "readonly": 1 if "readonly" in a or "disabled" in a else 0, "selector": selector, "options": []}
        for attr, col in (("minlength", "min_length"), ("maxlength", "max_length")):
            if a.get(attr, "").isdigit():
                el[col] = int(a[attr])
        for attr, col in (("min", "min_value"), ("max", "max_value")):
            try:
                if a.get(attr) not in (None, "") and f["type"] == "NUMBER":
                    el[col] = float(a[attr])
            except ValueError:
                pass
        if a.get("pattern"):
            el["format"], el["pattern"] = "REGEX", a["pattern"]
        if a.get("value") and f["type"] in TEXT_LIKE | {"NUMBER", "DATE"}:
            el["default_value"] = a["value"]
        if f["type"] == "SELECT":
            texts = [" ".join(t.split()) for t in f.get("_opt_text", [])]
            el["options"] = [t or v for v, t in zip(f["options"], texts) if (t or v)]
            if el["options"] and (f["options"][0] == "" or re.search(r"선택|select", el["options"][0], re.I)):
                el["options"] = el["options"][1:]
        if f["type"] == "FILE" and a.get("accept"):
            el["options"] = [x.strip() for x in a["accept"].split(",") if x.strip()]
        if f["type"] == "BUTTON":
            el["action"] = guess_action(f"{text} {a.get('value', '')} {ident} {name}")
            el["element_key"] = _key(ident or name or el["action"].lower(), idx)
        if f["type"] == "GRID":
            el["options"] = [c for c in f["options"] if c]
            if not el["options"]:
                continue
            el["label"] = a.get("aria-label") or a.get("summary") or "목록"
            el["element_key"] = _key(ident or "grid", idx)
            el["selector"] = f"#{ident}" if ident else "table"
        if f["type"] == "RADIO":
            group = radios.get(name or ident)
            value = (p.labels.get(ident) if ident else None) or f.get("label") or a.get("value") or label
            if group:
                group["options"].append(value)
                group["required"] = group["required"] or el["required"]
                continue
            el["options"] = [value]
            el["label"] = a.get("aria-label") or a.get("title") or name or label
            el["selector"] = f"[name=\"{name}\"]" if name else selector
            radios[name or ident] = el
        out.append(el)
    # 같은 key 중복 방지
    seen: dict[str, int] = {}
    for el in out:
        k = el["element_key"]
        if k in seen:
            seen[k] += 1
            el["element_key"] = f"{k}_{seen[k]}"
        else:
            seen[k] = 1
    return {"title": " ".join(p.title.split()), "elements": out}


# ---------------------------------------------------------------------------
def playwright_draft(screen: dict, elements: list[dict], base_url: str = "") -> str:
    """화면 모델 → Playwright 테스트 초안(TypeScript). 기대 결과 확인 부분은 TODO 로 남긴다(실제 메시지·URL 을 모르므로)."""
    url = screen.get("url") or "/"
    full = (base_url.rstrip("/") + url) if base_url and url.startswith("/") else url
    inputs = [e for e in elements if (e.get("element_type") or "").upper() not in ("BUTTON", "GRID", "LABEL") and e.get("selector")
              and not e.get("readonly")]
    buttons = [e for e in elements if (e.get("element_type") or "").upper() == "BUTTON" and e.get("selector")]
    save = next((e for e in buttons if (e.get("action") or "").upper() == "SAVE"), buttons[0] if buttons else None)

    def valid(e):
        t = (e.get("element_type") or "").upper()
        fmt = (e.get("format") or TYPE_FORMAT.get(t) or "").upper()
        if fmt in FORMAT_SAMPLES:
            return FORMAT_SAMPLES[fmt][0]
        if t == "NUMBER":
            return _num(e.get("min_value") if e.get("min_value") is not None else 1)
        n = e.get("min_length") or 2
        return "가" * int(min(max(n, 2), e.get("max_length") or 10))

    def fill(e, value):
        t = (e.get("element_type") or "").upper()
        sel = json.dumps(e["selector"], ensure_ascii=False)
        if t == "SELECT":
            opts = _options(e)
            return f"  await page.locator({sel}).selectOption({{ index: 1 }});" if opts else f"  // {e['label']}: 선택 값 지정 필요"
        if t in ("CHECKBOX", "RADIO"):
            return f"  await page.locator({sel}).first().check();"
        if t == "FILE":
            return f"  // {e['label']}: await page.locator({sel}).setInputFiles('fixtures/sample.pdf');"
        return f"  await page.locator({sel}).fill({json.dumps(value, ensure_ascii=False)});"

    lines = [
        "// AX-QA 화면 모델에서 생성한 Playwright 테스트 초안입니다.",
        f"// 화면: {screen.get('screen_code')} {screen.get('name')} (모델 버전 {screen.get('version')}, 생성기 {GENERATOR_VERSION})",
        "// TODO 표시된 기대 결과는 실제 화면의 안내 문구·이동 경로에 맞게 바꾸세요. 결과는 AX-QA Playwright 연계로 수집됩니다.",
        "import { test, expect } from '@playwright/test';",
        "",
        f"const PAGE_URL = {json.dumps(full, ensure_ascii=False)};",
        "",
        "async function fillValid(page) {",
        *[fill(e, valid(e)) for e in inputs],
        "}",
        "",
        f"test.describe({json.dumps(str(screen.get('screen_code')) + ' ' + str(screen.get('name')), ensure_ascii=False)}, () => {{",
        "  test('화면 진입', async ({ page }) => {",
        "    await page.goto(PAGE_URL);",
        *[f"    await expect(page.locator({json.dumps(e['selector'], ensure_ascii=False)}).first()).toBeVisible();" for e in inputs[:20]],
        "  });",
    ]
    if save:
        lines += [
            "",
            "  test('정상 입력 저장', async ({ page }) => {",
            "    await page.goto(PAGE_URL);",
            "    await fillValid(page);",
            f"    await page.locator({json.dumps(save['selector'], ensure_ascii=False)}).first().click();",
            "    // TODO: 저장 완료 안내 확인 — 예) await expect(page.getByText('저장되었습니다')).toBeVisible();",
            "  });",
        ]
        for e in [x for x in inputs if x.get("required")]:
            sel = json.dumps(e["selector"], ensure_ascii=False)
            t = (e.get("element_type") or "").upper()
            if t == "RADIO":  # 라디오는 선택을 해제할 수 없어 자동화 초안에서 제외
                lines += ["", f"  // 필수 누락: {e['label']} — 라디오는 선택 해제가 불가능하므로 수동 확인 항목으로 남깁니다."]
                continue
            clear = {"SELECT": f"    await page.locator({sel}).first().selectOption({{ index: 0 }}); // 첫 항목이 '선택' 안내 항목이라고 가정",
                     "CHECKBOX": f"    await page.locator({sel}).first().uncheck();",
                     "FILE": f"    await page.locator({sel}).first().setInputFiles([]);"}.get(t, f"    await page.locator({sel}).first().fill('');")
            lines += [
                "",
                f"  test({json.dumps('필수 누락: ' + str(e['label']), ensure_ascii=False)}, async ({{ page }}) => {{",
                "    await page.goto(PAGE_URL);",
                "    await fillValid(page);",
                clear,
                f"    await page.locator({json.dumps(save['selector'], ensure_ascii=False)}).first().click();",
                f"    // TODO: '{e['label']}' 필수 안내 확인 — 예) await expect(page.getByText('{e['label']}')).toBeVisible();",
                "    await expect(page).toHaveURL(new RegExp(PAGE_URL.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&')));",
                "  });",
            ]
            if e.get("max_length") and (e.get("element_type") or "").upper() in TEXT_LIKE:
                title = json.dumps("최대 길이 초과: " + str(e["label"]), ensure_ascii=False)
                lines += [
                    "",
                    f"  test({title}, async ({{ page }}) => {{",
                    "    await page.goto(PAGE_URL);",
                    f"    await page.locator({sel}).first().fill('가'.repeat({int(e['max_length']) + 1}));",
                    f"    const v = await page.locator({sel}).first().inputValue();",
                    f"    expect(v.length).toBeLessThanOrEqual({int(e['max_length'])}); // maxlength 미적용 시 서버 검증을 확인",
                    "  });",
                ]
    lines.append("});")
    return "\n".join(lines) + "\n"
