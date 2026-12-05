"""RFP 요구사항 추출 + 과거 제안서 매칭 + 3색 분류."""
import re

from . import llm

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


def extract_requirements(rfp_text: str) -> list[dict]:
    """RFP → [{id, category, text}]"""
    res = llm.ask_json(
        "당신은 B2B 제안 전문가입니다. RFP에서 요구사항을 추출해 "
        '[{"id":"REQ-01","category":"회사소개|수행실적|방법론|보안|연동|유지보수|특수요구|WBS|견적","text":"..."}] 형식으로 답하세요.',
        rfp_text,
    )
    if isinstance(res, list) and res:
        return res
    # 데모 모드: 'REQ-01 | 카테고리 | 내용' 형식 파싱
    reqs = []
    for line in rfp_text.splitlines():
        m = re.match(r"\s*(REQ-\d+)\s*\|\s*(.+?)\s*\|\s*(.+)", line)
        if m:
            reqs.append({"id": m.group(1), "category": m.group(2), "text": m.group(3)})
    return reqs


def classify(req: dict, chunks: list[dict]) -> dict:
    """요구사항 1건을 green/yellow/red로 분류하고 근거 청크를 붙인다."""
    best, score = None, 0.0
    for c in chunks:
        s = similarity(req["text"] + req["category"], c["text"] + c["section"])
        if s > score:
            best, score = c, s
    if any(k in req["category"] for k in RED_CATEGORIES):
        color = "red"
    elif best and score >= GREEN_THRESHOLD:
        color = "green"
    else:
        color = "yellow"
    return {**req, "color": color, "score": round(score, 2),
            "evidence": best if color == "green" else None}
