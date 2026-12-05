"""문서(PDF/DOCX/TXT) → 텍스트 추출, 과거 제안서 → 섹션 단위 청크."""
import io
import re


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
