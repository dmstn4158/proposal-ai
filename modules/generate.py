"""분류 결과별 초안 생성. 초록=과거 기반, 노랑=담당자 입력 요구, 빨강=초안(검토 필수)."""
from . import llm

PHASES = [("착수·요구사항 분석", 4), ("설계", 6), ("개발", 12), ("통합 테스트", 4), ("이행·오픈", 3), ("안정화", 4)]
GRADES = [("PM", 1, 1200), ("PL/아키텍트", 1, 1000), ("개발자", 4, 800), ("QA", 1, 650)]  # 직급, 인원, 월 단가(만원) - 가정값


def draft_green(item: dict, customer: str) -> str:
    ev = item["evidence"]
    base = ev["text"].replace("넥스트브릿지", "당사")
    res = llm.ask_json(
        "과거 제안서 문단을 근거로 고객사 요구사항에 맞게 제안서 문단을 작성하세요. "
        "근거에 없는 사실(수치, 실적, 인증)은 절대 추가하지 마세요. "
        '{"draft":"..."} 형식.',
        f"고객사: {customer}\n요구사항: {item['text']}\n근거 문단: {ev['text']}",
        where=f"{item['id']} 초안 작성",
    )
    if isinstance(res, dict) and str(res.get("draft", "")).strip():
        return str(res["draft"])
    if res is not None:  # None이면 ask_json이 이미 실패를 기록했다
        llm.note_fallback(f"{item['id']} 초안 작성", "응답에 draft 항목이 없음")
    return f"{customer}의 요구사항에 대해 아래와 같이 제안드립니다.\n\n{base}"


def draft_yellow(item: dict) -> str:
    return ""  # 근거가 없으므로 비워 두고 담당자 입력을 강제


def draft_wbs() -> str:
    lines, week = ["단계 | 기간(주) | 누적 종료 주차"], 0
    for name, w in PHASES:
        week += w
        lines.append(f"{name} | {w} | {week}주차")
    lines.append("\n※ 초안입니다. 고객사 일정·인력 상황에 맞춰 담당자가 수정해야 합니다.")
    return "\n".join(lines)


def draft_estimate() -> str:
    months = sum(w for _, w in PHASES) / 4
    lines, total = ["직급 | 인원 | 투입(개월) | 월 단가(만원) | 금액(만원)"], 0
    for g, n, price in GRADES:
        amt = round(n * months * price)
        total += amt
        lines.append(f"{g} | {n} | {months:.2f} | {price:,} | {amt:,}")
    lines.append(f"합계 | | | | {total:,}")
    lines.append("\n※ 임의 가정 단가 기반 초안입니다. 실제 사내 단가표로 반드시 수정·승인하세요.")
    return "\n".join(lines)


def make_draft(item: dict, customer: str) -> str:
    if item["color"] == "green":
        return draft_green(item, customer)
    if item["color"] == "yellow":
        return draft_yellow(item)
    return draft_estimate() if "견적" in item["category"] or "비용" in item["category"] else draft_wbs()
