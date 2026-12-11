from unittest.mock import patch

import pytest

from modules import llm, store
from modules.analyze import classify, extract_requirements, parse_requirements
from modules.extract import ExtractError, extract_text
from modules.verify import internal_notes, missing_conditions, unsupported_numbers


# ---------- 2. 파일 검사 ----------
@pytest.mark.parametrize("name, data, expected", [
    ("기존제안.hwp", b"abc", "지원하지 않는 형식"),
    ("요구사항.doc", b"abc", "DOCX·PPTX·PDF로 다시 저장"),
    ("이미지.png", b"\x89PNG", "지원하지 않는 형식"),
    ("빈파일.txt", b"", "빈 파일"),
    ("빈파일.pdf", b"", "빈 파일"),
    ("공백만.txt", b"  \r\n\n ", "글자를 찾지 못했습니다"),
    ("깨진.pdf", b"%PDF-1.4 not really", "읽지 못했습니다"),
    ("깨진.docx", b"PK\x03\x04broken", "읽지 못했습니다"),
    ("깨진.pptx", b"garbage", "읽지 못했습니다"),
])
def test_bad_files_raise_friendly_message(name, data, expected):
    with pytest.raises(ExtractError, match=expected):
        extract_text(name, data)


def test_txt_cp949_is_decoded():
    assert extract_text("메모장.txt", "[회사소개]\n한글 내용".encode("cp949")).startswith("[회사소개]")


# ---------- 3. 숫자 검증 ----------
EVIDENCE = "최근 5년간 물류 ERP 구축 12건을 수행했습니다. 전문 인력 85명이 1,200만원 규모 사업을 수행합니다."


def test_numbers_in_evidence_are_allowed():
    assert unsupported_numbers("물류 ERP 12건, 인력 85명, 1200만원 사업.", EVIDENCE) == []


def test_new_numbers_are_flagged_with_kind():
    found = unsupported_numbers("2015년 설립, 인력 300명, 구축 40건, 계약 7억원 규모.", EVIDENCE)
    assert [(f["text"], f["kind"]) for f in found] == [
        ("2015년", "연도·기간"), ("300명", "인원"), ("40건", "건수"), ("7억원", "금액")]


def test_known_limit_same_value_different_unit_passes():
    # 한계: 값만 비교하므로 근거의 '5년간'이 있으면 '5억원'도 통과한다 (README 한계에 기재)
    assert unsupported_numbers("계약 5억원", EVIDENCE) == []


def test_list_markers_ignored_but_requirement_numbers_flagged():
    assert unsupported_numbers("1. 첫째 항목\n2) 둘째 항목\n① 셋째", EVIDENCE) == []
    # RFP가 요구한 '24시간 365일'을 근거 없이 약속하면 경고 대상
    found = unsupported_numbers("24시간 365일 장애 대응을 제공합니다.", EVIDENCE)
    assert [f["text"] for f in found] == ["24시간", "365일"]


def test_internal_notes_detected_and_removed_from_export():
    from modules.export_pptx import _clean
    text = "본문입니다.\n[확인 필요] 의료 실적 근거 없음\n마지막 문장."
    assert internal_notes(text) == ["[확인 필요] 의료 실적 근거 없음"]
    assert _clean(text) == "본문입니다.\n마지막 문장."


# ---------- 요구 수치 조건 (분류 보강) ----------
SUPPORT = "오픈 후 12개월 무상 하자보수를 제공하며, 평일 09~18시 헬프데스크와 장애 등급별 대응 시간 기준(긴급 2시간 이내)을 운영합니다."


@pytest.mark.parametrize("req, evidence, missing", [
    ("24시간 365일 장애 대응 체계를 기술하시오.", SUPPORT, ["24시간", "365일"]),
    ("최근 5년간 구축 실적을 기술하시오.", "최근 5년간 물류 ERP 구축 12건", []),      # 근거에도 같은 표현 → 유지
    ("최근 5년 실적", "최근 5년간 실적", []),                                       # 5년 == 5년간
    ("가용률 99.9% 이상", "가용률 99.90%를 보장", []),                               # 99.9 == 99.90
    ("가용률 99.9% 이상", "가용률 99%", ["99.9%"]),
    ("12시간 이내 복구", SUPPORT, ["12시간"]),                                       # 근거의 12개월과 다른 조건
    ("구축 실적 10건, 투입 인력 30명 이상", "구축 10건, 인력 25명", ["30명"]),
    ("HL7 FHIR 표준 연동 및 ISMS-P 인증", SUPPORT, []),                             # 단위 없는 숫자는 조건 아님
])
def test_missing_conditions(req, evidence, missing):
    assert missing_conditions(req, evidence) == missing


def test_classify_demotes_green_when_numbers_unsupported():
    chunk = {"source": "A.txt", "section": "유지보수", "text": SUPPORT}
    item = classify({"id": "REQ-06", "category": "유지보수", "text": "24시간 365일 장애 대응 체계와 하자보수 기간을 기술하시오."}, [chunk])
    assert item["color"] == "yellow" and item["evidence"] is None
    assert item["reason"].startswith("요구 수치 확인 필요: 24시간, 365일")
    assert item["reference"] is chunk


def test_classify_keeps_green_when_same_condition_in_evidence():
    chunk = {"source": "A.txt", "section": "수행실적", "text": "최근 5년간 물류 ERP 구축 12건, 재고 관리 시스템 고도화 7건을 수행했습니다."}
    item = classify({"id": "REQ-02", "category": "수행실적", "text": "최근 5년간 물류 ERP 및 재고 관리 시스템 구축 실적을 기술하시오."}, [chunk])
    assert item["color"] == "green" and item["reason"] is None


# ---------- 1. AI 실패 기록 ----------
def test_ai_failure_is_tracked(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    rfp = "REQ-01 | 보안 | 보안 방안을 기술하시오."
    with patch("anthropic.Anthropic", side_effect=RuntimeError("network down")), llm.track_fallbacks() as fb:
        reqs = extract_requirements(rfp)
    assert reqs == [{"id": "REQ-01", "category": "보안", "text": "보안 방안을 기술하시오."}]
    assert fb == [{"where": "요구사항 추출", "reason": "RuntimeError"}]


def test_failure_reason_is_readable():
    class BadRequestError(Exception):
        pass
    assert llm._reason(BadRequestError("400 Your credit balance is too low")) == "API 크레딧 부족"
    assert llm._reason(RuntimeError("x")) == "RuntimeError"


def test_no_key_is_not_a_failure():
    with llm.track_fallbacks() as fb:
        extract_requirements("REQ-01 | 보안 | 보안 방안을 기술하시오.")
    assert fb == []


def test_free_form_rfp_parsed_without_ai():
    reqs = parse_requirements("1. 개인정보 보호 방안을 기술하시오.\n2. 사업 비용 견적을 제시하시오.\n참고 사항")
    assert [(r["id"], r["category"]) for r in reqs] == [("REQ-01", "보안"), ("REQ-02", "견적")]


# ---------- 7. 보관함 ----------
def test_store_persists_dedupes_and_deletes():
    assert store.save_proposal("a.txt", "[회사소개]\n내용") is True
    assert store.save_proposal("a-copy.txt", "[회사소개]\n내용") is False  # 같은 내용
    store.save_proposal("b.txt", "[보안]\n다른 내용")
    rows = store.list_proposals()  # 새 연결로 다시 읽어도 남아 있다
    assert [r["name"] for r in rows] == ["a.txt", "b.txt"]
    store.delete_proposal(rows[0]["id"])
    assert [n for n, _ in store.load_proposals()] == ["b.txt"]
