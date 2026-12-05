import glob
import os

import streamlit as st

from modules import llm
from modules.analyze import classify, extract_requirements
from modules.export_pptx import NotApproved, export_pptx
from modules.extract import extract_text, split_chunks
from modules.generate import make_draft

st.set_page_config(page_title="제안핏 ProposalFit", page_icon="📝", layout="wide")
BADGE = {"green": "🟢 과거 제안서 기반", "yellow": "🟡 신규 요구사항 (담당자 입력 필수)", "red": "🔴 초안만 작성 (검토·승인 필수)"}

st.title("📝 제안핏 ProposalFit")
st.caption("RFP·RFI를 분석하고 과거 제안서를 근거로 초안을 쓰되, 신규·고위험 항목은 담당자가 확정합니다.")
if llm.available():
    st.success("AI 모드: Claude API 사용 중")
else:
    st.warning("데모 모드: API 키 없이 규칙 기반으로 동작합니다. (.env에 ANTHROPIC_API_KEY를 넣으면 Claude를 사용합니다)")

# ---------- 1. 입력 ----------
with st.sidebar:
    st.header("1. 자료 입력")
    customer = st.text_input("고객사명", "한빛물류")
    project = st.text_input("사업명", "통합 물류 관리 플랫폼 구축")
    vendor = st.text_input("제안사명", "넥스트브릿지(가상)")
    past_files = st.file_uploader("과거 제안서 (PPTX/PDF/DOCX/TXT)", accept_multiple_files=True)
    rfp_file = st.file_uploader("신규 RFP/RFI", type=["pdf", "docx", "pptx", "txt"])
    use_sample = st.button("샘플 데이터 불러오기")
    run = st.button("분석 및 초안 생성", type="primary")

if use_sample:
    st.session_state["sample"] = True
if st.session_state.get("sample"):
    st.sidebar.info("샘플(가상) 제안서 3건과 RFP를 사용합니다.")

if run:
    chunks, rfp_text = [], ""
    if st.session_state.get("sample") and not past_files:
        for p in sorted(glob.glob("data/past_proposals/*.txt")):
            chunks += split_chunks(os.path.basename(p), open(p, encoding="utf-8").read())
        rfp_text = open("data/sample_rfp.txt", encoding="utf-8").read()
    else:
        for f in past_files:
            chunks += split_chunks(f.name, extract_text(f.name, f.getvalue()))
        if rfp_file:
            rfp_text = extract_text(rfp_file.name, rfp_file.getvalue())
    if not chunks or not rfp_text:
        st.error("과거 제안서와 RFP를 올리거나 '샘플 데이터 불러오기'를 눌러 주세요.")
    else:
        with st.spinner("RFP 분석 및 초안 생성 중..."):
            items = [classify(r, chunks) for r in extract_requirements(rfp_text)]
            st.session_state["items"] = items
            st.session_state["customer"] = customer
            st.session_state["project"] = project
            st.session_state["vendor"] = vendor
            st.session_state["state"] = {
                i["id"]: {"text": make_draft(i, customer), "approved": False} for i in items}
            st.session_state["n_chunks"] = len(chunks)

# ---------- 2. 검토·승인 ----------
items = st.session_state.get("items")
if not items:
    st.info("왼쪽에서 자료를 입력하고 '분석 및 초안 생성'을 누르세요.")
    st.stop()

state = st.session_state["state"]
c = {k: sum(1 for i in items if i["color"] == k) for k in BADGE}
summary = st.container()  # 승인 수는 아래 체크박스를 반영한 뒤 채운다

st.subheader("2. 항목별 검토·승인")
for i in items:
    s = state[i["id"]]
    mark = "✅" if s["approved"] else "⬜"
    with st.expander(f'{mark} {i["id"]} [{i["category"]}] {BADGE[i["color"]]}', expanded=not s["approved"]):
        st.write(f'**요구사항:** {i["text"]}')
        if i["color"] == "green":
            st.caption(f'근거: {i["evidence"]["source"]} / {i["evidence"]["section"]} (유사도 {i["score"]})')
        elif i["color"] == "yellow":
            st.caption("과거 제안서에 근거가 없습니다. 담당자가 직접 작성해 주세요.")
        else:
            st.caption("AI 초안입니다. 담당자가 수정하고 승인해야 최종본에 반영됩니다.")
        txt = st.text_area("제안서 본문", s["text"], key=f'txt_{i["id"]}', height=180)
        s["text"] = txt
        ok = st.checkbox("검토 완료, 이 내용으로 승인", value=s["approved"], key=f'ok_{i["id"]}')
        if ok and not txt.strip():
            st.error("내용이 비어 있어 승인할 수 없습니다.")
            ok = False
        s["approved"] = ok

# 이번 실행의 체크박스 값을 반영한 뒤 집계해야 마지막 승인 직후 바로 내보내기가 열린다
approved = sum(1 for i in items if state[i["id"]]["approved"])
with summary:
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("🟢 자동 작성", c["green"]); m2.metric("🟡 신규 요구", c["yellow"])
    m3.metric("🔴 검토 필수", c["red"]); m4.metric("승인 완료", f"{approved}/{len(items)}")
    st.progress(approved / len(items))

# ---------- 3. 내보내기 ----------
st.subheader("3. 고객 발표용 제안서(PPTX) 내보내기")
if approved < len(items):
    st.warning(f"미승인 항목 {len(items) - approved}건이 남아 있어 내보낼 수 없습니다.")
else:
    try:
        st.download_button("제안요약서 PPTX 다운로드",
                           export_pptx(st.session_state["customer"], items, state,
                                       project=st.session_state.get("project", ""),
                                       vendor=st.session_state.get("vendor", "제안사")),
                           file_name=f'{st.session_state["customer"]}_제안요약서.pptx',
                           type="primary")
    except NotApproved as e:
        st.error(str(e))
