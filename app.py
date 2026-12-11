import re
import time
from datetime import datetime
from pathlib import Path

import streamlit as st

from modules import llm, store
from modules.analyze import classify, extract_requirements
from modules.export_pptx import NotApproved, export_pptx
from modules.extract import SUPPORTED, ExtractError, extract_text, split_chunks
from modules.generate import make_draft
from modules.verify import internal_notes, unsupported_numbers

BASE = Path(__file__).resolve().parent
SAMPLE_PAST = BASE / "data" / "past_proposals"
SAMPLE_RFPS = BASE / "data" / "sample_rfps"
FALLBACK_MSG = "AI 호출 실패로 데모 방식으로 작성했습니다."
DEFAULT_VENDOR = "넥스트브릿지(가상)"

st.set_page_config(page_title="제안핏 ProposalFit", page_icon="📝", layout="wide")
BADGE = {"green": "🟢 과거 제안서 기반", "yellow": "🟡 신규 요구사항 (담당자 입력 필수)", "red": "🔴 초안만 작성 (검토·승인 필수)"}


# ---------- 도우미 ----------
def sample_rfps() -> dict:
    return {p.stem: p for p in sorted(SAMPLE_RFPS.glob("*.txt"))}


def rfp_header(text: str) -> dict:
    """샘플 RFP 머리글의 '고객사: …', '사업명: …'을 읽는다."""
    meta = {}
    for line in text.splitlines()[:6]:
        m = re.match(r"\s*(고객사|사업명)\s*:\s*(.+)", line)
        if m:
            meta[m.group(1)] = m.group(2).strip()
    return meta


def load_sample():
    """샘플 모드로 바꾸고 고객사·사업명을 고른 샘플 RFP에 맞춘다. (콜백이라 위젯 값 변경 가능)"""
    path = sample_rfps().get(st.session_state.get("sample_choice"))
    if path is None:
        return
    meta = rfp_header(path.read_text(encoding="utf-8"))
    st.session_state["sample"] = True
    st.session_state["in_customer"] = meta.get("고객사", st.session_state["in_customer"])
    st.session_state["in_project"] = meta.get("사업명", st.session_state["in_project"])
    st.session_state["in_vendor"] = DEFAULT_VENDOR


def on_sample_choice():
    if st.session_state.get("sample"):
        load_sample()


def collect_inputs(past_files, rfp_file):
    """→ (근거 청크, RFP 텍스트, RFP 이름, 안내 문구 목록). 읽을 수 없는 파일은 건너뛰고 안내만 남긴다."""
    notices = []
    if st.session_state.get("sample"):
        chunks = []
        for p in sorted(SAMPLE_PAST.glob("*.txt")):
            chunks += split_chunks(p.name, p.read_text(encoding="utf-8"))
        path = sample_rfps()[st.session_state["sample_choice"]]
        return chunks, path.read_text(encoding="utf-8"), path.name, notices

    for f in past_files or []:
        try:
            text = extract_text(f.name, f.getvalue())
        except ExtractError as e:
            notices.append(str(e))
            continue
        if not split_chunks(f.name, text):
            notices.append(f"'{f.name}'은(는) 내용이 너무 짧아 근거로 쓸 수 없습니다. (30자 이상 문단 필요)")
            continue
        store.save_proposal(f.name, text)
    chunks = [c for name, text in store.load_proposals() for c in split_chunks(name, text)]

    rfp_text, rfp_name = "", ""
    if rfp_file is not None:
        try:
            rfp_text, rfp_name = extract_text(rfp_file.name, rfp_file.getvalue()), rfp_file.name
        except ExtractError as e:
            notices.append(str(e))
    return chunks, rfp_text, rfp_name, notices


def analyze(chunks, rfp_text, customer):
    """→ (items, drafts, fallbacks)"""
    with llm.track_fallbacks() as fb:
        items, drafts = [], {}
        reqs = extract_requirements(rfp_text)
        for r in reqs:
            it = classify(r, chunks)
            before = len(fb)
            drafts[it["id"]] = make_draft(it, customer)
            it["fallback"] = len(fb) > before
            items.append(it)
    return items, drafts, list(fb)


def log_event(item_id, action, before, after):
    st.session_state["history"].append({
        "시각": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "항목": item_id, "동작": action,
        "변경 전 글자 수": len(before), "변경 후 글자 수": len(after)})


# ---------- 초기 상태 ----------
st.session_state.setdefault("in_customer", "한빛물류")
st.session_state.setdefault("in_project", "통합 물류 관리 플랫폼 구축")
st.session_state.setdefault("in_vendor", DEFAULT_VENDOR)
st.session_state.setdefault("history", [])
st.session_state.setdefault("run_seq", 0)

st.title("📝 제안핏 ProposalFit")
st.caption("RFP·RFI를 분석하고 과거 제안서를 근거로 초안을 쓰되, 신규·고위험 항목은 담당자가 확정합니다.")
if llm.available():
    st.success("AI 모드: Claude API 사용 중")
else:
    st.warning("데모 모드: API 키 없이 규칙 기반으로 동작합니다. (.env에 ANTHROPIC_API_KEY를 넣으면 Claude를 사용합니다)")

# ---------- 1. 입력 ----------
with st.sidebar:
    st.header("1. 자료 입력")
    st.text_input("고객사명", key="in_customer")
    st.text_input("사업명", key="in_project")
    st.text_input("제안사명", key="in_vendor")

    st.subheader("샘플 (가상 데이터)")
    st.selectbox("샘플 RFP", list(sample_rfps()), key="sample_choice", on_change=on_sample_choice)
    st.button("샘플 데이터 불러오기", key="btn_sample", on_click=load_sample)
    if st.session_state.get("sample"):
        st.info(f"샘플 사용 중: 과거 제안서 3건 + {st.session_state['sample_choice']}")
        st.button("샘플 해제 (직접 올린 파일 사용)", key="btn_unsample",
                  on_click=lambda: st.session_state.update(sample=False))

    st.subheader("직접 올리기")
    exts = "·".join(e.lstrip(".").upper() for e in SUPPORTED)
    # type=을 지정하지 않고 서버에서 검사해, 지원하지 않는 형식도 한국어 안내 문구로 알려 준다
    past_files = st.file_uploader(f"과거 제안서 ({exts})", accept_multiple_files=True, key="up_past")
    rfp_file = st.file_uploader(f"신규 RFP/RFI ({exts})", key="up_rfp")
    run = st.button("분석 및 초안 생성", type="primary", key="btn_run")

    library = store.list_proposals()
    with st.expander(f"과거 제안서 보관함 ({len(library)}건)"):
        st.caption("직접 올린 과거 제안서는 분석할 때 이 PC의 보관함(SQLite)에 텍스트로 저장되어 앱을 다시 켜도 유지됩니다. 샘플 모드에서는 쓰지 않습니다.")
        if not library:
            st.caption("저장된 제안서가 없습니다.")
        for p in library:
            c1, c2 = st.columns([4, 1], vertical_alignment="center")
            c1.markdown(f"**{p['name']}**  \n{p['chars']:,}자 · {p['created_at'].replace('T', ' ')}")
            c2.button("삭제", key=f"del_{p['id']}", on_click=store.delete_proposal, args=(p["id"],))

if run:
    chunks, rfp_text, rfp_name, notices = collect_inputs(past_files, rfp_file)
    st.session_state["notices"] = notices
    if not chunks or not rfp_text:
        st.session_state["notices"].append(
            "과거 제안서(또는 보관함)와 RFP가 모두 있어야 분석할 수 있습니다. 파일을 올리거나 '샘플 데이터 불러오기'를 눌러 주세요.")
    else:
        customer = st.session_state["in_customer"]
        t0 = time.perf_counter()
        with st.spinner("RFP 분석 및 초안 생성 중..."):
            items, drafts, fallbacks = analyze(chunks, rfp_text, customer)
        if not items:
            st.session_state["notices"].append(
                "RFP에서 요구사항을 찾지 못했습니다. 데모 모드에서는 'REQ-01 | 분류 | 내용' 형식이나 "
                "'1. ~을 제시하시오'처럼 번호가 붙은 요구 문장을 인식합니다.")
        else:
            for k in [k for k in st.session_state if str(k).startswith(("txt_", "ok_"))]:
                del st.session_state[k]  # 이전 분석의 입력값이 새 분석에 섞이지 않게 정리
            st.session_state["run_seq"] += 1
            st.session_state["history"] = []
            st.session_state["run"] = {
                "id": st.session_state["run_seq"], "items": items,
                "state": {i["id"]: {"text": drafts[i["id"]], "approved": False} for i in items},
                "customer": customer, "project": st.session_state["in_project"],
                "vendor": st.session_state["in_vendor"], "rfp_name": rfp_name, "n_chunks": len(chunks),
                "elapsed": time.perf_counter() - t0, "fallbacks": fallbacks,
                "mode": ("AI" if llm.available() else "데모") + (" (일부 데모 대체)" if fallbacks else ""),
            }

for n in st.session_state.get("notices", []):
    st.info(n)

# ---------- 2. 검토·승인 ----------
result = st.session_state.get("run")
if not result:
    st.info("왼쪽에서 자료를 입력하고 '분석 및 초안 생성'을 누르세요.")
    st.stop()

items, state, rid = result["items"], result["state"], result["id"]
if result["fallbacks"]:
    where = ", ".join(dict.fromkeys(f["where"] for f in result["fallbacks"]))
    why = ", ".join(dict.fromkeys(f["reason"] for f in result["fallbacks"]))
    st.warning(f"⚠️ {FALLBACK_MSG} (원인: {why} / 대상: {where}) "
               "네트워크·API 키·크레딧을 확인한 뒤 다시 분석하면 AI로 작성됩니다.")

# 이번 실행에서 바뀐 입력값을 먼저 반영한다 (위젯을 그리기 전이라 승인 해제 등 값 변경이 가능)
flash, num_warn = {}, {}
for i in items:
    s = state[i["id"]]
    txt_key, ok_key = f"txt_{rid}_{i['id']}", f"ok_{rid}_{i['id']}"
    st.session_state.setdefault(txt_key, s["text"])
    st.session_state.setdefault(ok_key, s["approved"])
    new_txt, revoked = st.session_state[txt_key], False
    if new_txt != s["text"]:
        log_event(i["id"], "수정", s["text"], new_txt)
        if s["approved"]:
            revoked = True
            st.session_state[ok_key] = False
            flash[i["id"]] = ("info", "승인 후 내용이 바뀌어 승인을 해제했습니다. 다시 검토하고 승인해 주세요.")
        s["text"] = new_txt
    new_ok = st.session_state[ok_key]
    if new_ok and not new_txt.strip():
        st.session_state[ok_key] = new_ok = False
        flash[i["id"]] = ("error", "내용이 비어 있어 승인할 수 없습니다.")
    if new_ok != s["approved"]:
        action = "승인" if new_ok else ("승인 해제(내용 수정)" if revoked else "승인 취소")
        log_event(i["id"], action, new_txt, new_txt)
        s["approved"] = new_ok
    if i["color"] == "green":
        num_warn[i["id"]] = unsupported_numbers(s["text"], i["evidence"]["text"])

c = {k: sum(1 for i in items if i["color"] == k) for k in BADGE}
approved = sum(1 for i in items if state[i["id"]]["approved"])
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("🟢 자동 작성", c["green"])
m2.metric("🟡 신규 요구", c["yellow"])
m3.metric("🔴 검토 필수", c["red"])
m4.metric("승인 완료", f"{approved}/{len(items)}")
m5.metric("⚠️ 숫자 확인", sum(1 for v in num_warn.values() if v))
st.progress(approved / len(items))
st.caption(f"분석 소요 {result['elapsed']:.1f}초 · {result['mode']} 모드 · 근거 문단 {result['n_chunks']}개"
           + (f" · RFP: {result['rfp_name']}" if result["rfp_name"] else ""))

st.subheader("2. 항목별 검토·승인")
for i in items:
    s = state[i["id"]]
    mark = "✅" if s["approved"] else "⬜"
    with st.expander(f'{mark} {i["id"]} [{i["category"]}] {BADGE[i["color"]]}', expanded=not s["approved"]):
        st.write(f'**요구사항:** {i["text"]}')
        if i["color"] == "green":
            st.caption(f'근거: {i["evidence"]["source"]} / {i["evidence"]["section"]} (유사도 {i["score"]})')
        elif i["color"] == "yellow" and i.get("reason"):
            st.warning(f'⚠️ {i["reason"]} — 비슷한 문단은 있지만 요구 수치를 충족한다는 근거가 없어 담당자가 직접 작성해야 합니다.')
            ref = i["reference"]
            st.caption(f'참고 문단: {ref["source"]} / {ref["section"]} (유사도 {i["score"]}) — {ref["text"]}')
        elif i["color"] == "yellow":
            st.caption("과거 제안서에 근거가 없습니다. 담당자가 직접 작성해 주세요.")
        else:
            st.caption("AI 초안입니다. 담당자가 수정하고 승인해야 최종본에 반영됩니다.")
        if i.get("fallback"):
            st.warning(f"⚠️ {FALLBACK_MSG}")
        nums = num_warn.get(i["id"])
        if nums:
            listed = ", ".join(f"{n['text']}({n['kind']})" for n in nums)
            st.warning(f"근거 문단에 없는 숫자가 있습니다: {listed} — 사실인지 확인하고 수정하거나 근거를 보강한 뒤 승인하세요.")
        if internal_notes(s["text"]):
            st.warning("AI가 남긴 '[확인 필요 …]' 메모가 본문에 있습니다. 확인한 뒤 지우고 승인하세요. "
                       "(내보낼 때 해당 줄은 빠지지만, 앞뒤 문장이 어색해질 수 있습니다)")
        st.text_area("제안서 본문", key=f"txt_{rid}_{i['id']}", height=180)
        if i["id"] in flash:
            kind, msg = flash[i["id"]]
            (st.error if kind == "error" else st.info)(msg)
        st.checkbox("검토 완료, 이 내용으로 승인", key=f"ok_{rid}_{i['id']}")

history = st.session_state["history"]
with st.expander(f"수정·승인 이력 ({len(history)}건)"):
    if history:
        # st.dataframe/st.table은 pandas가 필요한데, 일부 PC(애플리케이션 제어 정책)에서 pandas DLL이 차단되어 마크다운 표로 그린다
        cols = list(history[0])
        rows = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        rows += ["| " + " | ".join(str(e[c]) for c in cols) + " |" for e in history[::-1]]
        st.markdown("\n".join(rows))
    else:
        st.caption("아직 수정하거나 승인한 항목이 없습니다.")

# ---------- 3. 내보내기 ----------
st.subheader("3. 고객 발표용 제안서(PPTX) 내보내기")
if approved < len(items):
    st.warning(f"미승인 항목 {len(items) - approved}건이 남아 있어 내보낼 수 없습니다.")
else:
    try:
        st.download_button("제안요약서 PPTX 다운로드",
                           export_pptx(result["customer"], items, state,
                                       project=result["project"], vendor=result["vendor"] or "제안사"),
                           file_name=f'{result["customer"]}_제안요약서.pptx',
                           type="primary", key="btn_download")
    except NotApproved as e:
        st.error(str(e))
