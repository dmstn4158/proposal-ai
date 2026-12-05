"""문서(PDF/DOCX/PPTX/TXT) → 텍스트 추출, 과거 제안서 → 섹션 단위 청크."""
import io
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


def extract_text(name: str, data: bytes) -> str:
    lower = name.lower()
    if lower.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if lower.endswith(".docx"):
        from docx import Document
        doc = Document(io.BytesIO(data))
        return "\n".join(p.text for p in doc.paragraphs)
    if lower.endswith(".pptx"):
        return _pptx_text(data)
    return data.decode("utf-8", errors="ignore")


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
