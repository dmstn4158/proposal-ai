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
