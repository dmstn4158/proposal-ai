"""문서(PDF/DOCX/PPTX/TXT) → 텍스트 추출, 과거 제안서 → 섹션 단위 청크."""
import io
import os
import re


def _shape_lines(shapes):
    """PPTX 도형(그룹·표 포함)에서 텍스트 줄을 모은다."""
    for sh in shapes:
        if getattr(sh, "shapes", None) is not None and sh.shape_type == 6:  # 그룹
            yield from _shape_lines(sh.shapes)
        if getattr(sh, "has_table", False) and sh.has_table:
            for row in sh.table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    yield " | ".join(cells)
        elif getattr(sh, "has_text_frame", False) and sh.has_text_frame:
            for line in sh.text_frame.text.splitlines():
                if line.strip():
                    yield line.strip()


def _pptx_text(data: bytes) -> str:
    """슬라이드마다 '[슬라이드 제목]' 머리글을 붙여 섹션 단위로 만든다."""
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    parts = []
    for n, slide in enumerate(prs.slides, 1):
        lines = list(_shape_lines(slide.shapes))
        body = "\n".join(lines).strip()
        if len(body) < 20:  # 장 구분 슬라이드 등은 건너뜀
            continue
        title = next((l for l in lines if 2 <= len(l) <= 40), f"슬라이드 {n}")
        title = re.sub(r"[\[\]]", "", title)
        parts.append(f"[{title}]\n{body}")
    return "\n".join(parts)


SUPPORTED = (".pdf", ".docx", ".pptx", ".txt")
OLD_FORMATS = (".doc", ".ppt", ".hwp", ".hwpx", ".xls", ".xlsx")


class ExtractError(Exception):
    """사용자에게 그대로 보여 줄 안내 문구를 담는다."""


def _decode_txt(data: bytes) -> str:
    """UTF-8 → CP949(한글 Windows 메모장 기본) 순으로 시도한다."""
    for enc in ("utf-8-sig", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _docx_text(data: bytes) -> str:
    from docx import Document
    doc = Document(io.BytesIO(data))
    lines = [p.text for p in doc.paragraphs]
    for table in doc.tables:  # RFP 요구사항은 표로 오는 경우가 많다
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines)


def _read(ext: str, data: bytes) -> str:
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if ext == ".docx":
        return _docx_text(data)
    if ext == ".pptx":
        return _pptx_text(data)
    return _decode_txt(data)


def extract_text(name: str, data: bytes) -> str:
    """파일 → 텍스트. 읽을 수 없으면 안내 문구를 담은 ExtractError를 던진다."""
    ext = os.path.splitext(name.lower())[1]
    if ext not in SUPPORTED:
        hint = " DOCX·PPTX·PDF로 다시 저장해서 올려 주세요." if ext in OLD_FORMATS else ""
        raise ExtractError(f"'{name}'은(는) 지원하지 않는 형식입니다. PDF·DOCX·PPTX·TXT만 올릴 수 있습니다.{hint}")
    if not data:
        raise ExtractError(f"'{name}'은(는) 빈 파일(0바이트)입니다. 내용이 있는 파일을 올려 주세요.")
    try:
        text = _read(ext, data)
    except Exception:
        raise ExtractError(f"'{name}'을(를) 읽지 못했습니다. 파일이 손상됐거나 암호가 걸려 있는지 확인해 주세요.") from None
    if not text.strip():
        raise ExtractError(f"'{name}'에서 글자를 찾지 못했습니다. 스캔 이미지로 된 PDF는 지원하지 않습니다.")
    return text


def split_chunks(doc_name: str, text: str) -> list[dict]:
    """[섹션명] 헤더가 있으면 섹션 단위로, 없으면 문단 단위로 나눈다."""
    chunks = []
    parts = re.split(r"^\[(.+?)\]\s*$", text, flags=re.M)
    if len(parts) > 1:
        for i in range(1, len(parts), 2):
            body = parts[i + 1].strip()
            if body:
                chunks.append({"source": doc_name, "section": parts[i], "text": body})
    else:
        for para in [p.strip() for p in text.split("\n\n") if len(p.strip()) > 30]:
            chunks.append({"source": doc_name, "section": "본문", "text": para})
    return chunks
