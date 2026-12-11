"""AppTest로 '샘플 불러오기 → 분석 → 승인 → PPTX 내보내기'를 끝까지 돌리는 도우미.

pytest(tests/test_app.py)와 scripts/run_sample_tests.py가 함께 쓴다.
"""
import io
import time
from pathlib import Path

from pptx import Presentation
from streamlit.testing.v1 import AppTest

from modules.export_pptx import export_pptx
from modules.verify import internal_notes, unsupported_numbers

APP = str(Path(__file__).resolve().parent.parent / "app.py")
FILLED = "담당자가 직접 작성한 제안 내용입니다. 고객 요구에 맞춰 세부 수행 방안을 제시합니다."


def new_app(timeout: float = 30) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=timeout)
    at.run()
    return at


def run_flow(sample: str, timeout: float = 300) -> dict:
    """샘플 1건을 끝까지 돌리고 측정값을 돌려준다."""
    t_start = time.perf_counter()
    at = new_app(timeout)
    at.selectbox(key="sample_choice").select(sample).run()
    at.button(key="btn_sample").click().run()
    at.button(key="btn_run").click().run()
    assert not at.exception, at.exception
    res = at.session_state["run"]
    items, rid = res["items"], res["id"]
    key = lambda kind, i: f"{kind}_{rid}_{i['id']}"
    out = {
        "sample": sample, "customer": res["customer"], "mode": res["mode"], "n": len(items),
        "green": sum(i["color"] == "green" for i in items),
        "yellow": sum(i["color"] == "yellow" for i in items),
        "red": sum(i["color"] == "red" for i in items),
        "analysis_sec": res["elapsed"], "fallbacks": res["fallbacks"],
        "num_warnings": int(at.metric[4].value),
        "items": [{k: i.get(k) for k in ("id", "category", "color", "score", "reason")}
                  | {"source": (i.get("evidence") or {}).get("source"),
                     "section": (i.get("evidence") or {}).get("section")} for i in items],
    }

    out["internal_notes"] = sum(bool(internal_notes(s["text"])) for s in res["state"].values())
    out["number_details"] = {i["id"]: [n["text"] for n in unsupported_numbers(res["state"][i["id"]]["text"], i["evidence"]["text"])]
                             for i in items if i["color"] == "green"}

    # (1) 분석 직후: 자동 승인 0건, 내보내기 버튼 없음
    out["approved_after_analysis"] = sum(s["approved"] for s in res["state"].values())
    out["export_blocked_before_approval"] = not at.get("download_button")

    # (2) 빈 항목(노랑)까지 모두 체크 → 빈 항목은 승인이 거부되어야 한다
    for i in items:
        at.checkbox(key=key("ok", i)).check()
    at.run()
    empty = [i["id"] for i in items if not res["state"][i["id"]]["text"].strip()]
    state = at.session_state["run"]["state"]
    out["empty_items"] = len(empty)
    out["empty_approved"] = sum(state[e]["approved"] for e in empty)
    out["export_blocked_with_empty"] = not at.get("download_button") if empty else True

    # (3) 빈 항목을 채우고 승인
    for e in empty:
        at.text_area(key=f"txt_{rid}_{e}").set_value(FILLED)
    at.run()
    for e in empty:
        at.checkbox(key=f"ok_{rid}_{e}").check()
    at.run()
    assert not at.exception, at.exception
    state = at.session_state["run"]["state"]
    out["approved_final"] = sum(s["approved"] for s in state.values())
    out["download_shown"] = bool(at.get("download_button"))
    out["history"] = len(at.session_state["history"])

    # (4) 다운로드 버튼과 같은 함수로 PPTX를 만들어 열어 본다
    res = at.session_state["run"]
    data = export_pptx(res["customer"], res["items"], res["state"], project=res["project"], vendor=res["vendor"])
    out["pptx_bytes"] = len(data)
    out["pptx_slides"] = len(Presentation(io.BytesIO(data)).slides)
    out["total_sec"] = time.perf_counter() - t_start
    out["warnings_shown"] = [w.value for w in at.warning]
    return out
