"""승인된 항목만 DOCX로 내보낸다. 미승인 항목이 있으면 거부."""
import io

from docx import Document


class NotApproved(Exception):
    pass


def export_docx(customer: str, items: list[dict], state: dict) -> bytes:
    pending = [i["id"] for i in items if not state[i["id"]]["approved"]]
    if pending:
        raise NotApproved(f"미승인 항목이 있어 내보낼 수 없습니다: {', '.join(pending)}")
    doc = Document()
    doc.add_heading(f"{customer} 제안서", 0)
    for i in items:
        doc.add_heading(f'{i["id"]}. {i["category"]}', 1)
        doc.add_paragraph(f'요구사항: {i["text"]}')
        doc.add_paragraph(state[i["id"]]["text"])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
