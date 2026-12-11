"""승인된 항목을 '고객 발표용 제안요약서(PPTX)'로 내보낸다.

구성: 표지 → 목차 → Ⅰ 제안사 소개 → Ⅱ 제안 개요 → Ⅲ 제안 내용(일정·견적 포함) → Ⅳ 기타(맺음말)
- 미승인 항목이 하나라도 있으면 내보내지 않는다 (NotApproved).
- 슬라이드 노트에는 '발표 대본'만 넣는다. 내부 근거·유사도 같은 정보는 넣지 않는다.
- 'AI 초안', '임의 가정' 같은 내부 안내 문구(※ 줄)는 고객용 파일에서 제거한다.
"""
import io
import math
import re
from datetime import date

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

FONT = "Malgun Gothic"
W, H = 11.69, 8.27  # A4 가로 (샘플 제안요약서와 동일)
NAVY, BLUE, LIGHT = RGBColor(0x12, 0x30, 0x6B), RGBColor(0x1F, 0x6F, 0xD1), RGBColor(0xEA, 0xF2, 0xFC)
INK, GRAY, LINE, WHITE = RGBColor(0x1F, 0x29, 0x37), RGBColor(0x6B, 0x72, 0x80), RGBColor(0xD1, 0xD5, 0xDB), RGBColor(0xFF, 0xFF, 0xFF)

SECTIONS = ["제안사 소개", "제안 개요", "제안 내용", "기타"]
ROMAN = ["Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ"]
SECTION_OF = {"회사소개": 0, "수행실적": 0, "방법론": 1, "추진전략": 1, "제안배경": 1}
SCHEDULE_KEYS = ("WBS", "일정")
ESTIMATE_KEYS = ("견적", "비용")


class NotApproved(Exception):
    pass


# ---------------------------------------------------------------- 공통 도구
def _is_schedule(cat): return any(k in cat for k in SCHEDULE_KEYS)
def _is_estimate(cat): return any(k in cat for k in ESTIMATE_KEYS)


def _clean(text: str) -> str:
    """고객용 파일에서 내부 안내 줄(※ ... 초안/가정/담당자)을 제거한다."""
    keep = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("※") and any(k in s for k in ("초안", "가정", "담당자", "승인")):
            continue
        if re.match(r"\[(확인 필요|검토 필요|TODO|TBD)", s, re.I):  # AI가 남긴 내부 확인 메모
            continue
        keep.append(line)
    return "\n".join(keep).strip()


def _paragraphs(text: str) -> list:
    """줄바꿈/문장 단위로 나눈다."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        pieces = [s.strip() for s in re.split(r"(?<=[.!?。])\s+", line) if s.strip()]
        for s in pieces:  # "1. 시큐어 코딩"의 "1."처럼 번호만 떨어진 조각은 다음 문장에 붙인다
            if out and re.fullmatch(r"\d{1,2}[.)]|[①-⑳]", out[-1]):
                out[-1] = f"{out[-1]} {s}"
            else:
                out.append(s)
    return out


def _est_height(paras, width_in, size):
    """텍스트가 차지할 높이(인치)를 대략 추정한다. 한글은 글자 폭≈글자 크기."""
    cpl = max(8, int(width_in * 72 / (size * 0.95)))
    lines = sum(max(1, math.ceil((len(p) + 2) / cpl)) for p in paras)
    return (lines * size * 1.5 + len(paras) * size * 0.55) / 72


def _pick_size(paras, width_in, height_in, hi=17, lo=11):
    for size in range(hi, lo - 1, -1):
        if _est_height(paras, width_in, size) <= height_in:
            return size
    return None


def _split_pages(paras, width_in, height_in):
    """한 장에 안 들어가면 여러 장으로 나눈다."""
    if _pick_size(paras, width_in, height_in):
        return [paras]
    pages, cur = [], []
    for p in paras:
        if cur and _est_height(cur + [p], width_in, 12) > height_in:
            pages.append(cur)
            cur = []
        cur.append(p)
    if cur:
        pages.append(cur)
    return pages


def _text(slide, x, y, w, h, text, size, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.size, r.font.bold, r.font.name = Pt(size), bold, FONT
    r.font.color.rgb = color
    return tb


def _rect(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(0.75)
    s.shadow.inherit = False
    return s


def _notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


# ---------------------------------------------------------------- 슬라이드 틀
class Deck:
    def __init__(self, customer, project, vendor, today):
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        self.customer, self.project, self.vendor, self.today = customer, project, vendor, today
        self.page = 0

    def blank(self):
        self.page += 1
        return self.prs.slides.add_slide(self.prs.slide_layouts[6])

    def chrome(self, s, sec_idx):
        """상단 머리글 + 우상단 장 표시 + 하단 바닥글."""
        _text(s, 0.6, 0.3, 7, 0.25, f"{self.customer} {self.project} 제안요약서", 10, GRAY)
        for i in range(4):  # Ⅰ Ⅱ Ⅲ Ⅳ 표시
            on = i == sec_idx
            c = _rect(s, 9.4 + i * 0.5, 0.27, 0.32, 0.32, NAVY if on else WHITE, None if on else LINE, MSO_SHAPE.OVAL)
            tf = c.text_frame
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            r = p.add_run()
            r.text = ROMAN[i]
            r.font.size, r.font.bold, r.font.name = Pt(9), True, FONT
            r.font.color.rgb = WHITE if on else GRAY
        _rect(s, 0.6, 7.62, W - 1.2, 0.01, LINE)
        _text(s, 0.6, 7.72, 5, 0.3, self.customer, 11, NAVY, True)
        _text(s, W - 4.1, 7.72, 3.5, 0.3, f"{self.vendor}    {self.page}", 10, GRAY, align=PP_ALIGN.RIGHT)

    def title(self, s, no, text):
        c = _rect(s, 0.6, 0.85, 0.55, 0.55, BLUE, None, MSO_SHAPE.OVAL)
        tf = c.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = f"{no:02d}"
        r.font.size, r.font.bold, r.font.name = Pt(14), True, FONT
        r.font.color.rgb = WHITE
        _text(s, 1.3, 0.85, 9.5, 0.55, text, 26, NAVY, True, anchor=MSO_ANCHOR.MIDDLE)

    # ----- 개별 슬라이드
    def cover(self):
        s = self.blank()
        _rect(s, 0, 0, W, H, NAVY)
        _rect(s, 0.9, 2.55, 1.4, 0.06, RGBColor(0x6F, 0xA8, 0xF5))
        _text(s, 0.9, 1.5, 9.5, 0.5, self.customer, 22, RGBColor(0xCF, 0xE0, 0xFA), True)
        _text(s, 0.9, 2.0, 10, 0.5, f"「{self.project}」 사업", 18, WHITE)
        _text(s, 0.9, 2.9, 10, 1.0, "제안요약서", 44, WHITE, True)
        _text(s, 0.9, 4.3, 6, 0.4, self.today.strftime("%Y.%m.%d"), 16, RGBColor(0xCF, 0xE0, 0xFA))
        _text(s, 0.9, 7.2, 8, 0.4, self.vendor, 16, WHITE, True)
        _notes(s, f"안녕하십니까? {self.customer} {self.project} 사업을 제안하게 된 {self.vendor}입니다.\n지금부터 제안발표를 시작하도록 하겠습니다.")

    def toc(self, active):
        s = self.blank()
        self.chrome(s, -1)
        _text(s, 0.6, 0.85, 9, 0.6, "목  차", 28, NAVY, True)
        y = 2.0
        for i, name in enumerate(SECTIONS):
            if i not in active:
                continue
            _rect(s, 1.2, y, 9.3, 0.95, LIGHT)
            _rect(s, 1.2, y, 0.09, 0.95, BLUE)
            _text(s, 1.6, y, 1.0, 0.95, ROMAN[i], 26, BLUE, True, anchor=MSO_ANCHOR.MIDDLE)
            _text(s, 2.6, y, 7.5, 0.95, name, 20, INK, True, anchor=MSO_ANCHOR.MIDDLE)
            y += 1.2
        _notes(s, "제안발표는 " + ", ".join(SECTIONS[i] for i in sorted(active)) + " 순으로 진행하겠습니다.")

    def divider(self, idx):
        s = self.blank()
        _rect(s, 0, 0, W, H, NAVY)
        _text(s, 0.9, 3.0, 10, 1.0, f"{ROMAN[idx]}. {SECTIONS[idx]}", 40, WHITE, True)
        _rect(s, 0.9, 4.2, 1.4, 0.06, RGBColor(0x6F, 0xA8, 0xF5))
        _text(s, W - 4.1, 7.72, 3.5, 0.3, f"{self.vendor}    {self.page}", 10, RGBColor(0xCF, 0xE0, 0xFA), align=PP_ALIGN.RIGHT)
        _notes(s, f"다음은 {SECTIONS[idx]}입니다.")

    def content(self, sec_idx, no, item, paras, part=None, size=None, label=None):
        s = self.blank()
        self.chrome(s, sec_idx)
        title = (label or item["category"]) + (f" ({part})" if part else "")
        self.title(s, no, title)
        # 고객 요구사항 배너
        _rect(s, 0.6, 1.75, W - 1.2, 0.95, LIGHT)
        _rect(s, 0.6, 1.75, 0.09, 0.95, BLUE)
        _text(s, 0.9, 1.82, 1.6, 0.25, "고객 요구사항", 11, BLUE, True)
        _text(s, 0.9, 2.1, W - 1.9, 0.55, item["text"], 13, INK)
        # 제안 내용 카드: 내용 길이에 맞춰 높이를 줄인다 (최소 2.6 ~ 최대 4.45)
        top, max_h, width = 2.95, 4.45, W - 1.6
        size = size or _pick_size(paras, width - 0.4, max_h - 0.5, hi=18) or 12
        height = min(max_h, max(2.6, _est_height(paras, width - 0.4, size) + 0.8))
        _rect(s, 0.6, top, W - 1.2, height, WHITE, LINE)
        _rect(s, 0.6, top, 0.09, height, NAVY)
        tb = s.shapes.add_textbox(Inches(0.95), Inches(top + 0.25), Inches(width - 0.4), Inches(height - 0.5))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        for i, para in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(size * 0.5)
            r = p.add_run()
            r.text = "• " + para
            r.font.size, r.font.name = Pt(size), FONT
            r.font.color.rgb = INK
        first = " ".join(paras[:2])[:160]
        _notes(s, f"이어서 {item['category']} 부분입니다.\n{first}")

    def table(self, sec_idx, no, item, rows, extra, label=None):
        s = self.blank()
        self.chrome(s, sec_idx)
        self.title(s, no, label or item["category"])
        _rect(s, 0.6, 1.75, W - 1.2, 0.8, LIGHT)
        _rect(s, 0.6, 1.75, 0.09, 0.8, BLUE)
        _text(s, 0.9, 1.82, 1.6, 0.25, "고객 요구사항", 11, BLUE, True)
        _text(s, 0.9, 2.1, W - 1.9, 0.4, item["text"], 13, INK)
        n_rows, n_cols = len(rows), max(len(r) for r in rows)
        row_h = min(0.5, 4.2 / n_rows)
        shape = s.shapes.add_table(n_rows, n_cols, Inches(0.6), Inches(2.85), Inches(W - 1.2), Inches(row_h * n_rows))
        tbl = shape.table
        size = 13 if n_rows <= 9 else 11
        for ri, row in enumerate(rows):
            tbl.rows[ri].height = Inches(row_h)
            is_total = ri > 0 and row and row[0].strip() in ("합계", "총계")
            for ci in range(n_cols):
                cell = tbl.cell(ri, ci)
                cell.text = ""
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = cell.text_frame.paragraphs[0]
                p.alignment = PP_ALIGN.CENTER if ci > 0 else PP_ALIGN.LEFT
                r = p.add_run()
                r.text = row[ci].strip() if ci < len(row) else ""
                r.font.size, r.font.name = Pt(size), FONT
                r.font.bold = ri == 0 or is_total
                r.font.color.rgb = WHITE if ri == 0 else INK
                cell.fill.solid()
                cell.fill.fore_color.rgb = NAVY if ri == 0 else (LIGHT if is_total else WHITE)
        if extra:
            _text(s, 0.6, 2.85 + row_h * n_rows + 0.2, W - 1.2, 0.8, "\n".join(extra), 12, GRAY)
        _notes(s, f"{item['category']}입니다. 표의 순서대로 말씀드리겠습니다.")

    def closing(self):
        s = self.blank()
        self.chrome(s, 3)
        self.title(s, 1, "맺음말")
        _rect(s, 0.6, 2.2, W - 1.2, 3.2, LIGHT)
        _rect(s, 0.6, 2.2, 0.09, 3.2, BLUE)
        _text(s, 1.1, 2.2, W - 2.2, 3.2,
              f"{self.vendor}는 {self.customer}의 요구사항을 충실히 반영하여\n「{self.project}」 사업을 성공적으로 수행하겠습니다.\n\n경청해 주셔서 감사합니다.",
              22, NAVY, True, anchor=MSO_ANCHOR.MIDDLE)
        _notes(s, "이상으로 제안발표를 마치겠습니다. 경청해 주셔서 감사합니다.")


def _table_rows(text):
    rows, extra = [], []
    for line in text.splitlines():
        if "|" in line:
            rows.append([c for c in line.split("|")])
        elif line.strip():
            extra.append(line.strip())
    return (rows, extra) if len(rows) >= 2 else (None, None)


# ---------------------------------------------------------------- 진입점
def export_pptx(customer, items, state, project="", vendor="제안사", today=None) -> bytes:
    pending = [i["id"] for i in items if not state[i["id"]]["approved"]]
    if pending:
        raise NotApproved(f"미승인 항목이 있어 내보낼 수 없습니다: {', '.join(pending)}")
    d = Deck(customer, project or "제안", vendor, today or date.today())

    # 장별 분류 (제안 내용 안에서는 일반 → 일정 → 견적 순)
    groups = {0: [], 1: [], 2: [], 3: []}
    for it in items:
        cat = it["category"]
        sec = SECTION_OF.get(cat, 2)
        groups[sec].append(it)
    groups[2].sort(key=lambda it: (2 if _is_estimate(it["category"]) else 1 if _is_schedule(it["category"]) else 0))

    active = {i for i in (0, 1, 2) if groups[i]} | {3}
    d.cover()
    d.toc(active)
    CIRCLED = "①②③④⑤⑥⑦⑧⑨"
    for sec in (0, 1, 2):
        if not groups[sec]:
            continue
        d.divider(sec)
        no = 0
        total = {}
        for it in groups[sec]:
            total[it["category"]] = total.get(it["category"], 0) + 1
        seen = {}
        for it in groups[sec]:
            body = _clean(state[it["id"]]["text"])
            if not body:
                continue
            no += 1
            cat = it["category"]
            seen[cat] = seen.get(cat, 0) + 1
            label = cat if total[cat] == 1 else f"{cat} {CIRCLED[min(seen[cat], 9) - 1]}"
            rows, extra = _table_rows(body) if (_is_schedule(cat) or _is_estimate(cat)) else (None, None)
            if rows:
                d.table(sec, no, it, rows, extra, label)
                continue
            pages = _split_pages(_paragraphs(body), W - 2.0, 3.95)
            size = min((_pick_size(pg, W - 2.0, 3.95, hi=18) or 11) for pg in pages)  # 연속 장은 같은 크기
            for k, paras in enumerate(pages, 1):
                d.content(sec, no, it, paras, f"{k}/{len(pages)}" if len(pages) > 1 else None, size, label)
    d.divider(3)
    d.closing()

    buf = io.BytesIO()
    d.prs.save(buf)
    return buf.getvalue()
