"""초안에 근거 문단에 없는 숫자가 들어갔는지 검사한다 (AI가 실적·인원·금액을 지어내는 것 방지).

- 숫자는 쉼표를 뺀 값으로 비교한다. (1,200 == 1200)
- 근거 문단에 있는 숫자만 허용한다. RFP 요구사항의 숫자(예: '24시간 365일')도 허용하지 않는다:
  AI가 요구 수치를 그대로 '우리가 할 수 있다'고 옮겨 적는 경우를 잡기 위해서다.
- 줄 맨 앞의 목록 번호(1. 2) ①)는 검사하지 않는다.
- 한계: '십여 명', '수백 건'처럼 한글로 쓴 수는 잡지 못한다. 값만 비교하므로 단위가 달라도 같은 수면 통과한다.
"""
import re

_NUM = r"\d[\d,]*(?:\.\d+)?"
# 숫자 뒤에 붙는 단위 → 종류 (긴 단위를 먼저 검사)
UNIT_KIND = [
    (("억원", "만원", "천원", "억", "원", "달러", "USD"), "금액"),
    (("명", "인", "M/M", "MM"), "인원"),
    (("년도", "년"), "연도·기간"),
    (("건", "개사", "곳", "개 사"), "건수"),
    (("개월", "주", "일", "시간", "분"), "기간"),
    (("%", "퍼센트"), "비율"),
]
_TOKEN = re.compile(rf"({_NUM})\s*([가-힣A-Za-z/%]*)")


def _kind(unit: str, value: str) -> str:
    for units, kind in UNIT_KIND:
        if any(unit.startswith(u) for u in units):
            return kind
    if re.fullmatch(r"(19|20)\d\d", value):
        return "연도·기간"
    return "숫자"


def _numbers(text: str) -> set[str]:
    return {m.group(1).replace(",", "").rstrip(".") for m in _TOKEN.finditer(text or "")}


# ---------- 요구 수치 조건 (분류 보강용) ----------
# 요구사항의 '24시간', '365일', '99.9%', '5년간', '10건', '30명' 같은 수치 조건을 (값, 단위)로 뽑는다.
# 단위는 긴 것부터 맞춰 정규화한다: '5년간'→(5, 년), '12개월'→(12, 개월). 값만 같고 단위가 다르면 다른 조건이다.
CONDITION_UNITS = sorted(
    ["억원", "만원", "천원", "억", "원", "달러", "명", "인", "M/M", "MM", "년도", "년", "건", "개사", "곳",
     "개월", "개", "주", "일", "시간", "분", "초", "회", "%", "퍼센트", "배"], key=len, reverse=True)
_UNIT_ALIAS = {"퍼센트": "%", "년도": "년", "MM": "M/M"}


def _match_unit(unit: str) -> str | None:
    """단위 문자열 앞부분에 맞는 단위(원문 표기). '년간'→'년', '명의'→'명'."""
    return next((u for u in CONDITION_UNITS if unit.startswith(u)), None)


def _canon_value(raw: str) -> str:
    v = raw.replace(",", "").rstrip(".")
    if "." in v:
        v = v.rstrip("0").rstrip(".")
    return v.lstrip("0") or "0"


def numeric_conditions(text: str) -> list[dict]:
    """단위가 붙은 수치 조건만 [{text, key:(값, 단위)}]로 돌려준다. 'HL7'처럼 영문자에 붙은 숫자는 제외."""
    out, seen = [], set()
    text = text or ""
    for m in _TOKEN.finditer(text):
        if m.start() > 0 and re.match(r"[A-Za-z0-9.\-]", text[m.start() - 1]):
            continue
        unit = _match_unit(m.group(2))
        if unit is None:
            continue
        key = (_canon_value(m.group(1)), _UNIT_ALIAS.get(unit, unit))
        if key not in seen:
            seen.add(key)
            out.append({"text": m.group(1) + unit, "key": key})
    return out


def missing_conditions(requirement: str, evidence: str) -> list[str]:
    """요구사항의 수치 조건 중 근거 문단에 같은 (값, 단위)가 없는 것의 원문 표기."""
    have = {c["key"] for c in numeric_conditions(evidence)}
    return [c["text"] for c in numeric_conditions(requirement) if c["key"] not in have]


_NOTE = re.compile(r"^\s*\[(확인 필요|검토 필요|TODO|TBD)", re.I)


def internal_notes(text: str) -> list[str]:
    """AI가 남긴 '[확인 필요 …]' 같은 내부 메모 줄. 고객용 파일에 들어가면 안 된다."""
    return [line.strip() for line in (text or "").splitlines() if _NOTE.match(line)]


def unsupported_numbers(draft: str, *sources: str) -> list[dict]:
    """draft 안의 숫자 중 sources(근거 문단)에 없는 것을 [{text, value, kind}]로 돌려준다."""
    allowed = set().union(*(_numbers(s) for s in sources)) if sources else set()
    found, seen = [], set()
    for line in (draft or "").splitlines():
        body = re.sub(r"^\s*(?:\d{1,2}[.)]\s|[①-⑳])", "", line)  # 목록 번호 제외
        for m in _TOKEN.finditer(body):
            value = m.group(1).replace(",", "").rstrip(".")
            if not value or value in allowed or value in seen:
                continue
            seen.add(value)
            unit = m.group(2)
            found.append({"text": (m.group(1) + unit).strip(), "value": value, "kind": _kind(unit, value)})
    return found
