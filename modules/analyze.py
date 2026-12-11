"""RFP 요구사항 추출 + 과거 제안서 매칭 + 3색 분류."""
import re

from . import llm
from .verify import missing_conditions

# 이 카테고리는 근거가 있어도 항상 '빨강(초안만, 승인 필수)'
RED_CATEGORIES = ("WBS", "견적", "일정", "비용")
GREEN_THRESHOLD = 0.22  # 유사도 기준 (샘플 데이터로 조정한 값)


def _bigrams(s: str) -> set:
    s = re.sub(r"\s+", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def similarity(a: str, b: str) -> float:
    A, B = _bigrams(a), _bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / min(len(A), len(B))


# 규칙 기반 추출에서 분류를 추정할 때 쓰는 키워드 (앞쪽이 우선)
CATEGORY_KEYWORDS = [
    ("견적", ("견적", "비용", "가격", "금액")), ("WBS", ("WBS", "일정", "단계별")),
    ("수행실적", ("실적", "레퍼런스")), ("회사소개", ("회사", "일반 현황", "조직")),
    ("보안", ("보안", "개인정보", "취약점")), ("연동", ("연동", "연계", "인터페이스")),
    ("유지보수", ("유지보수", "하자", "장애")), ("방법론", ("방법론", "수행 방안", "추진")),
]


def _guess_category(text: str) -> str:
    for cat, keys in CATEGORY_KEYWORDS:
        if any(k in text for k in keys):
            return cat
    return "특수요구"


def _normalize(raw: list) -> list[dict]:
    """AI 응답을 {id, category, text}로 정리한다. 형식이 틀린 행은 버리고 id 중복은 다시 매긴다."""
    reqs, seen = [], set()
    for n, r in enumerate(raw, 1):
        if not isinstance(r, dict) or not str(r.get("text", "")).strip():
            continue
        rid = str(r.get("id") or f"REQ-{n:02d}").strip()
        if rid in seen:
            rid = f"REQ-{n:02d}"
        seen.add(rid)
        text = str(r["text"]).strip()
        reqs.append({"id": rid, "category": str(r.get("category") or _guess_category(text)).strip(), "text": text})
    return reqs


def parse_requirements(rfp_text: str) -> list[dict]:
    """규칙 기반(데모) 추출.
    1순위 'REQ-01 | 카테고리 | 내용' 형식, 없으면 번호·글머리 목록 중 '~하시오/제시/기술' 문장."""
    reqs = []
    for line in rfp_text.splitlines():
        m = re.match(r"\s*(REQ-\d+)\s*\|\s*(.+?)\s*\|\s*(.+)", line)
        if m:
            reqs.append({"id": m.group(1), "category": m.group(2), "text": m.group(3).strip()})
    if reqs:
        return reqs
    for line in rfp_text.splitlines():
        m = re.match(r"\s*(?:\d{1,2}[.)]|[-•·○▶])\s*(.{10,})", line)
        if m and re.search(r"(하시오|제시|기술|하여야|할 것|바랍니다)", m.group(1)):
            text = m.group(1).strip()
            reqs.append({"id": f"REQ-{len(reqs) + 1:02d}", "category": _guess_category(text), "text": text})
    return reqs


def extract_requirements(rfp_text: str) -> list[dict]:
    """RFP → [{id, category, text}]. AI 실패 시 규칙 기반으로 대체한다."""
    res = llm.ask_json(
        "당신은 B2B 제안 전문가입니다. RFP에서 요구사항을 추출해 "
        '[{"id":"REQ-01","category":"회사소개|수행실적|방법론|보안|연동|유지보수|특수요구|WBS|견적","text":"..."}] 형식으로 답하세요.',
        rfp_text, where="요구사항 추출",
    )
    if res is not None:
        reqs = _normalize(res) if isinstance(res, list) else []
        if reqs:
            return reqs
        llm.note_fallback("요구사항 추출", "응답 형식이 요구사항 목록이 아님")
    return parse_requirements(rfp_text)


def classify(req: dict, chunks: list[dict]) -> dict:
    """요구사항 1건을 green/yellow/red로 분류하고 근거 청크를 붙인다."""
    best, score = None, 0.0
    for c in chunks:
        s = similarity(req["text"] + req["category"], c["text"] + c["section"])
        if s > score:
            best, score = c, s
    reason, reference = None, None
    if any(k in req["category"] for k in RED_CATEGORIES):
        color = "red"
    elif best and score >= GREEN_THRESHOLD:
        color = "green"
        # 문장이 비슷해도 요구 수치(24시간, 365일, 99.9% 등)를 근거가 뒷받침하지 못하면 초록으로 두지 않는다.
        # 예: 요구 '24시간 365일 대응' vs 근거 '평일 09~18시 헬프데스크'. 근거에도 '최근 5년간'이 있으면 초록 유지.
        missing = missing_conditions(req["text"], best["text"])
        if missing:
            color = "yellow"
            reason = f"요구 수치 확인 필요: {', '.join(missing)} (근거 문단에 같은 조건이 없음)"
            reference = best  # 담당자가 참고할 수 있게 가장 비슷한 문단은 남긴다 (초안에는 쓰지 않음)
    else:
        color = "yellow"
    return {**req, "color": color, "score": round(score, 2),
            "evidence": best if color == "green" else None, "reason": reason, "reference": reference}
