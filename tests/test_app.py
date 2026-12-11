"""앱 화면 동작 테스트 (AppTest, 데모 모드, 실제 API 호출 없음)."""
from unittest.mock import patch

import pytest

from tests.flow import new_app, run_flow

SAMPLES = ["01_물류_한빛물류", "02_금융_하나로손해보험", "03_제조_대성정밀", "04_의료_새솔병원"]


@pytest.mark.parametrize("sample", SAMPLES)
def test_full_flow_each_sample(sample):
    r = run_flow(sample)
    assert r["approved_after_analysis"] == 0          # 자동 확정 없음
    assert r["export_blocked_before_approval"]
    assert r["empty_approved"] == 0                    # 빈 항목은 승인 거부
    assert r["export_blocked_with_empty"]
    assert r["approved_final"] == r["n"] and r["download_shown"]
    assert r["pptx_slides"] > 3


def test_sample_header_fills_customer():
    at = new_app()
    at.selectbox(key="sample_choice").select("03_제조_대성정밀").run()
    at.button(key="btn_sample").click().run()
    assert at.text_input(key="in_customer").value == "대성정밀"
    assert at.text_input(key="in_project").value == "스마트공장 MES 고도화"


def test_ai_failure_shows_demo_notice(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("anthropic.Anthropic", side_effect=RuntimeError("network down")):
        at = new_app()
        at.button(key="btn_sample").click().run()
        at.button(key="btn_run").click().run()
    assert not at.exception
    texts = [w.value for w in at.warning]
    assert any("AI 호출 실패로 데모 방식으로 작성했습니다" in t for t in texts)
    assert at.session_state["run"]["mode"] == "AI (일부 데모 대체)"


def test_bad_uploads_show_notice_not_error():
    at = new_app()
    at.file_uploader(key="up_past").upload("빈파일.txt", b"")
    at.file_uploader(key="up_past").upload("옛날제안서.hwp", b"HWP Document File")
    at.file_uploader(key="up_rfp").upload("rfp.pptx", b"broken")
    at.button(key="btn_run").click().run()
    assert not at.exception and not at.error
    infos = " ".join(i.value for i in at.info)
    assert "빈 파일" in infos and "지원하지 않는 형식" in infos and "읽지 못했습니다" in infos
    assert "모두 있어야 분석할 수 있습니다" in infos


def test_uploaded_proposal_saved_to_library_and_used():
    at = new_app()
    past = "[보안]\n시큐어 코딩 가이드를 적용하고 오픈 전 모의해킹과 취약점 점검을 수행합니다.".encode()
    at.file_uploader(key="up_past").upload("우리제안서.txt", past)
    at.file_uploader(key="up_rfp").upload("rfp.txt", "REQ-01 | 보안 | 시큐어 코딩과 취약점 점검 방안".encode())
    at.button(key="btn_run").click().run()
    assert not at.exception
    assert at.session_state["run"]["items"][0]["color"] == "green"
    # 앱을 새로 켜도(새 AppTest) 보관함에 남아 있다
    at2 = new_app()
    assert any("우리제안서.txt" in m.value for m in at2.sidebar.markdown)
    at2.button(key=[b.key for b in at2.button if str(b.key).startswith("del_")][0]).click().run()
    assert not any("우리제안서.txt" in m.value for m in at2.sidebar.markdown)


def _analyzed():
    at = new_app()
    at.button(key="btn_sample").click().run()
    at.button(key="btn_run").click().run()
    return at, at.session_state["run"]


def test_medical_24x365_shown_as_yellow_with_reason():
    at = new_app()
    at.selectbox(key="sample_choice").select("04_의료_새솔병원").run()
    at.button(key="btn_sample").click().run()
    at.button(key="btn_run").click().run()
    req06 = next(i for i in at.session_state["run"]["items"] if i["id"] == "REQ-06")
    assert req06["color"] == "yellow"
    assert any("요구 수치 확인 필요: 24시간, 365일" in w.value for w in at.warning)
    assert any("참고 문단" in c.value for c in at.caption)


def test_number_warning_on_green_item():
    at, res = _analyzed()
    green = next(i for i in res["items"] if i["color"] == "green")
    k = f"txt_{res['id']}_{green['id']}"
    at.text_area(key=k).set_value(at.text_area(key=k).value + "\n당사는 2009년 설립 이후 320명의 인력을 보유하고 있습니다.").run()
    msgs = [w.value for w in at.warning if "근거 문단에 없는 숫자" in w.value]
    assert msgs and "2009년" in msgs[0] and "320명" in msgs[0]
    assert at.metric[4].value == "1"


def test_edit_after_approval_revokes_and_history_logged():
    at, res = _analyzed()
    first = res["items"][0]
    tk, ok = f"txt_{res['id']}_{first['id']}", f"ok_{res['id']}_{first['id']}"
    before = len(at.text_area(key=tk).value)
    at.checkbox(key=ok).check().run()
    assert at.session_state["run"]["state"][first["id"]]["approved"]
    at.text_area(key=tk).set_value(at.text_area(key=tk).value + " 추가").run()
    assert not at.session_state["run"]["state"][first["id"]]["approved"]
    assert at.checkbox(key=ok).value is False
    log = at.session_state["history"]
    assert [e["동작"] for e in log] == ["승인", "수정", "승인 해제(내용 수정)"]
    assert "승인 해제(내용 수정)" in " ".join(m.value for m in at.markdown)  # 이력 표가 화면에 보인다
    assert log[1]["변경 전 글자 수"] == before and log[1]["변경 후 글자 수"] == before + 3


def test_reanalysis_does_not_carry_old_text():
    at, res = _analyzed()
    first = res["items"][0]
    at.text_area(key=f"txt_{res['id']}_{first['id']}").set_value("예전 내용").run()
    at.selectbox(key="sample_choice").select("04_의료_새솔병원").run()
    at.button(key="btn_run").click().run()
    res2 = at.session_state["run"]
    assert res2["customer"] == "새솔병원"
    assert all(at.text_area(key=f"txt_{res2['id']}_{i['id']}").value != "예전 내용" for i in res2["items"])
    assert sum(s["approved"] for s in res2["state"].values()) == 0
