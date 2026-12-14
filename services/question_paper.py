"""Question paper text/file extraction, parser, and ReportLab A4 PDF generator."""

import base64
from io import BytesIO
import json
import os
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as xml_escape
import zipfile
import zlib

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from models import QuestionPaper, QuestionPaperHeaderField, QuestionPaperItem, QuestionPaperSection, db

NAVY = colors.HexColor("#1F3A93")
LIGHT_BG = colors.HexColor("#F4F7FC")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#475569")

SECTION_RE = re.compile(
    r"^(?:section|part|group)\s*[-–:]?\s*[a-z0-9ivx]+.*|"
    r"^(?:very\s+short|short|long|essay|mcq|multiple\s+choice|fill\s+in|true\s+or\s+false|"
    r"\d+\s*marks?\s+(?:questions?|section)).*$",
    re.IGNORECASE,
)
MARKS_TAG_RE = re.compile(
    r"(?:\(|\[|\s-\s)\s*(\d+)\s*(?:m|mk|mks|mark|marks)\s*(?:\)|\])?\s*$",
    re.IGNORECASE,
)
SECTION_MARKS_RE = re.compile(
    r"(?:×|x|\*)\s*(\d+)\s*(?:=|marks?)|(\d+)\s*(?:m|mark|marks)\s*(?:each)?",
    re.IGNORECASE,
)
QUESTION_START_RE = re.compile(r"^(?:q\.?\s*)?(\d+)\s*[.)]\s+(.+)$", re.IGNORECASE)
OR_LINE_RE = re.compile(r"^[\s\-—\(]*or[\s\-—\)]*$", re.IGNORECASE)


def _extract_docx_text(raw_bytes: bytes) -> str:
    """Extract paragraph text from a .docx Word archive using Python stdlib only."""
    lines: list[str] = []
    try:
        with zipfile.ZipFile(BytesIO(raw_bytes)) as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValueError("Invalid .docx file.")
            xml_data = zf.read("word/document.xml")
    except zipfile.BadZipFile as exc:
        raise ValueError("The uploaded .docx file appears corrupted.") from exc

    root = ET.fromstring(xml_data)
    ns_uri = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    for p in root.iter(f"{{{ns_uri}}}p"):
        parts = [t.text for t in p.iter(f"{{{ns_uri}}}t") if t.text]
        text_line = "".join(parts).strip()
        if text_line:
            lines.append(text_line)
    return "\n".join(lines)


def _unescape_pdf_literal(raw: str) -> str:
    """Decode common PDF literal string escape sequences."""
    out = []
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch == "\\" and i + 1 < len(raw):
            nxt = raw[i + 1]
            if nxt in ("n", "r"):
                out.append("\n")
                i += 2
                continue
            if nxt == "t":
                out.append(" ")
                i += 2
                continue
            if nxt in ("\\", "(", ")"):
                out.append(nxt)
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_pdf_text(raw_bytes: bytes) -> str:
    """Extract selectable text streams from standard Flate/ASCII85 text-based PDFs."""
    chunks: list[str] = []
    stream_re = re.compile(rb"stream[\r\n]+(.*?)[\r\n]*endstream", re.DOTALL)
    candidate_streams = [raw_bytes]
    for match in stream_re.finditer(raw_bytes):
        blob = match.group(1).strip()
        if blob.endswith(b"~>"):
            try:
                blob = base64.a85decode(blob, adobe=True)
            except Exception:
                try:
                    blob = base64.a85decode(blob[:-2])
                except Exception:
                    pass
        try:
            candidate_streams.append(zlib.decompress(blob))
        except zlib.error:
            candidate_streams.append(blob)

    token_re = re.compile(
        r"\(((?:\\.|[^\\()])*)\)\s*Tj|"
        r"\[((?:[^\[\]]|\([^)]*\))*)\]\s*TJ|"
        r"\b(T\*|Td|TD|Tm)\b"
    )
    lit_re = re.compile(r"\(((?:\\.|[^\\()])*)\)")

    for stream in candidate_streams:
        decoded = stream.decode("latin-1", errors="ignore")
        if "Tj" not in decoded and "TJ" not in decoded:
            continue
        for bt_block in re.findall(r"BT(.*?)ET", decoded, re.DOTALL):
            current_line: list[str] = []
            for m in token_re.finditer(bt_block):
                if m.group(1) is not None:
                    current_line.append(_unescape_pdf_literal(m.group(1)))
                elif m.group(2) is not None:
                    for sub in lit_re.findall(m.group(2)):
                        current_line.append(_unescape_pdf_literal(sub))
                elif m.group(3) is not None:
                    joined = " ".join("".join(current_line).split())
                    if joined:
                        chunks.append(joined)
                    current_line = []
            tail = " ".join("".join(current_line).split())
            if tail:
                chunks.append(tail)

    text = "\n".join(chunks).strip()
    if not text:
        raise ValueError(
            "No selectable text could be read from this PDF (it may be a scanned photo). "
            "Please upload a .docx / .txt file or paste the questions directly."
        )
    return text


def extract_text_from_upload(file_storage) -> str:
    """Extract plain question text from an uploaded .txt, .docx, or text-based .pdf file."""
    if not file_storage or not file_storage.filename:
        raise ValueError("Please choose a .txt, .docx, or .pdf file to extract.")

    _, ext = os.path.splitext(file_storage.filename.lower())
    file_storage.stream.seek(0)
    raw_bytes = file_storage.read()
    if not raw_bytes:
        raise ValueError("The uploaded file is empty.")
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise ValueError("Uploaded file must be 5 MB or smaller.")

    if ext == ".txt":
        return raw_bytes.decode("utf-8", errors="replace")
    if ext == ".docx":
        return _extract_docx_text(raw_bytes)
    if ext == ".pdf":
        return _extract_pdf_text(raw_bytes)

    raise ValueError("Supported file formats are .txt, .docx (Word), and text-based .pdf.")


def _strip_marks_tag(line: str, default_marks: int) -> tuple[str, int]:
    """Extract a trailing marks tag like [2 M] or (4 Marks) from a question line."""
    m = MARKS_TAG_RE.search(line)
    if m:
        marks = max(1, int(m.group(1)))
        cleaned = MARKS_TAG_RE.sub("", line).strip(" -–\t")
        return cleaned, marks
    return line.strip(), default_marks


def parse_questions_text(raw_text: str) -> list[dict]:
    """Parse extracted or pasted question text into structured marks sections & questions."""
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
    if not lines:
        return []

    sections: list[dict] = []
    current_sec: dict | None = None
    last_item: dict | None = None
    expecting_or = False

    def ensure_section(title: str = "Section I - Questions", marks: int = 2) -> dict:
        nonlocal current_sec
        if current_sec is None:
            current_sec = {"title": title, "marks_per_question": marks, "items": []}
            sections.append(current_sec)
        return current_sec

    for raw_line in lines:
        # Skip common school/header lines if extracting from an already formatted paper
        if re.match(r"^(?:general\s+instructions|prepared\s+by|all\s+the\s+best|page\s+\d+)", raw_line, re.IGNORECASE):
            continue

        if OR_LINE_RE.match(raw_line):
            expecting_or = True
            continue

        if SECTION_RE.match(raw_line) and not QUESTION_START_RE.match(raw_line):
            m_sec = SECTION_MARKS_RE.search(raw_line)
            sec_marks = 2
            if m_sec:
                sec_marks = int(m_sec.group(1) or m_sec.group(2) or 2)
            clean_title = re.sub(r"\s+\d+\s*[×x\*]\s*\d+\s*=\s*\d+\s*Marks?$", "", raw_line, flags=re.IGNORECASE).strip()
            current_sec = {
                "title": clean_title[:120] or "Question Section",
                "marks_per_question": max(1, sec_marks),
                "items": [],
            }
            sections.append(current_sec)
            last_item = None
            expecting_or = False
            continue

        q_match = QUESTION_START_RE.match(raw_line)
        if q_match:
            sec = ensure_section()
            body, marks = _strip_marks_tag(q_match.group(2), sec["marks_per_question"])
            if expecting_or and last_item is not None and not last_item["or_question_text"]:
                last_item["or_question_text"] = body
                expecting_or = False
                continue

            item = {
                "question_text": body,
                "or_question_text": "",
                "marks": marks,
            }
            sec["items"].append(item)
            last_item = item
            expecting_or = False
            continue

        # Handle "(OR) b) ..." or standalone "b) ..." right after OR
        if expecting_or and last_item is not None:
            clean_or, _ = _strip_marks_tag(re.sub(r"^(?:[ab]\)|[ab]\.)\s*", "", raw_line), last_item["marks"])
            last_item["or_question_text"] = (
                f"{last_item['or_question_text']} {clean_or}".strip()
                if last_item["or_question_text"]
                else clean_or
            )
            expecting_or = False
            continue

        # Continuation line for the previous question or un-numbered question
        if last_item is not None:
            body, marks = _strip_marks_tag(raw_line, last_item["marks"])
            if marks != last_item["marks"]:
                last_item["marks"] = marks
            last_item["question_text"] = f"{last_item['question_text']} {body}".strip()
        else:
            sec = ensure_section()
            body, marks = _strip_marks_tag(raw_line, sec["marks_per_question"])
            item = {"question_text": body, "or_question_text": "", "marks": marks}
            sec["items"].append(item)
            last_item = item

    # Remove empty sections; update default section marks from first item if inferred
    cleaned_sections = []
    for sec in sections:
        if not sec["items"]:
            continue
        if sec["items"]:
            first_m = sec["items"][0]["marks"]
            if all(it["marks"] == first_m for it in sec["items"]):
                sec["marks_per_question"] = first_m
        cleaned_sections.append(sec)
    return cleaned_sections


def serialize_paper_sections(paper: QuestionPaper) -> list[dict]:
    """Return JSON-friendly sections list for pre-populating the manual/edit builder."""
    return [
        {
            "title": sec.title,
            "marks_per_question": sec.marks_per_question,
            "items": [
                {
                    "question_text": it.question_text,
                    "or_question_text": it.or_question_text,
                    "marks": it.marks,
                }
                for it in sec.items
            ],
        }
        for sec in paper.sections
    ]


def save_paper_sections_from_json(paper: QuestionPaper, raw_json: str) -> int:
    """Replace a QuestionPaper's sections & items from validated builder JSON; return total marks."""
    try:
        parsed = json.loads(raw_json or "[]")
    except json.JSONDecodeError as exc:
        raise ValueError("Invalid question paper data submitted.") from exc

    if not isinstance(parsed, list) or not parsed:
        raise ValueError("Please add at least one section with at least one question.")

    # Clear existing sections cleanly
    for old_sec in list(paper.sections):
        db.session.delete(old_sec)
    db.session.flush()

    total_marks = 0
    sec_order = 0
    for sec_data in parsed:
        if not isinstance(sec_data, dict):
            continue
        sec_title = str(sec_data.get("title") or "").strip()[:120] or "Questions"
        try:
            sec_marks = max(1, int(sec_data.get("marks_per_question") or 2))
        except (TypeError, ValueError):
            sec_marks = 2

        raw_items = sec_data.get("items") or []
        valid_items = []
        for idx, it in enumerate(raw_items, start=1):
            if not isinstance(it, dict):
                continue
            q_text = str(it.get("question_text") or "").strip()
            if not q_text:
                continue
            or_text = str(it.get("or_question_text") or "").strip()
            try:
                q_marks = max(1, int(it.get("marks") or sec_marks))
            except (TypeError, ValueError):
                q_marks = sec_marks
            valid_items.append((q_text, or_text, q_marks, idx))

        if not valid_items:
            continue

        sec_order += 1
        sec_obj = QuestionPaperSection(
            paper_id=paper.id,
            title=sec_title,
            marks_per_question=sec_marks,
            sort_order=sec_order,
        )
        db.session.add(sec_obj)
        db.session.flush()

        for q_text, or_text, q_marks, q_order in valid_items:
            db.session.add(
                QuestionPaperItem(
                    section_id=sec_obj.id,
                    question_text=q_text,
                    or_question_text=or_text,
                    marks=q_marks,
                    sort_order=q_order,
                )
            )
            total_marks += q_marks

    if sec_order == 0:
        raise ValueError("Please add at least one question before saving.")

    paper.max_marks = total_marks
    return total_marks


def generate_question_paper_pdf(
    paper: QuestionPaper,
    site_settings: dict,
    header_fields: list[QuestionPaperHeaderField],
    logo_path: str | None = None,
) -> BytesIO:
    """Build a printable A4 Question Paper PDF into an in-memory BytesIO buffer."""
    buf = BytesIO()
    styles = getSampleStyleSheet()

    style_school = ParagraphStyle(
        "SchoolName", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=15.5,
        textColor=NAVY, alignment=1, spaceAfter=2, leading=18.5,
    )
    style_addr = ParagraphStyle(
        "Addr", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5,
        textColor=MUTED, alignment=1, spaceAfter=4, leading=11,
    )
    style_exam = ParagraphStyle(
        "ExamBanner", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10.5,
        textColor=colors.white, alignment=1, leading=13,
    )
    style_cell = ParagraphStyle(
        "MetaCell", parent=styles["Normal"], fontName="Helvetica", fontSize=9.2,
        textColor=colors.HexColor("#0F172A"), leading=13,
    )
    style_sec = ParagraphStyle(
        "SecHead", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10,
        textColor=NAVY, leading=13,
    )
    style_sec_marks = ParagraphStyle(
        "SecMarks", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9.5,
        textColor=NAVY, alignment=2, leading=13,
    )
    style_q = ParagraphStyle(
        "Question", parent=styles["Normal"], fontName="Helvetica", fontSize=9.6,
        textColor=colors.HexColor("#0F172A"), leading=13.5, spaceAfter=3,
    )
    style_or = ParagraphStyle(
        "OrLine", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.5,
        textColor=MUTED, alignment=1, spaceBefore=1, spaceAfter=2,
    )
    style_instr = ParagraphStyle(
        "Instr", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5,
        textColor=colors.HexColor("#334155"), leading=11.5,
    )

    teacher_label = paper.faculty.name if paper.faculty else "School Office"
    school_name = site_settings.get("school_name", "Vision IIT Foundation School")
    school_addr = site_settings.get("address", "")
    year_name = paper.academic_year.name if paper.academic_year else ""

    def draw_page_chrome(canvas, doc_obj):
        canvas.saveState()
        w, h = A4
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.8)
        canvas.rect(10 * mm, 10 * mm, w - 20 * mm, h - 20 * mm)
        canvas.setFont("Helvetica", 8.2)
        canvas.setFillColor(MUTED)
        canvas.drawString(14 * mm, 12.5 * mm, f"Prepared by: {teacher_label}")
        canvas.setFont("Helvetica-Bold", 8.2)
        canvas.drawCentredString(w / 2, 12.5 * mm, "*** ALL THE BEST ***")
        canvas.setFont("Helvetica", 8.2)
        canvas.drawRightString(w - 14 * mm, 12.5 * mm, f"Page {doc_obj.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=18 * mm,
        title=f"{paper.exam_title} - {paper.subject}",
    )

    story = []

    logo_cell = ""
    if logo_path and os.path.isfile(logo_path):
        logo_cell = Image(logo_path, width=18 * mm, height=18 * mm)

    header_text = [
        Paragraph(xml_escape(school_name.upper()), style_school),
        Paragraph(xml_escape(school_addr), style_addr),
    ]
    header_tbl = Table([[logo_cell, header_text]], colWidths=[22 * mm, 160 * mm])
    header_tbl.setStyle(
        TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ])
    )
    story.append(header_tbl)
    story.append(Spacer(1, 3))

    banner_parts = [xml_escape(paper.exam_title.upper())]
    if year_name:
        banner_parts.append(f"ACADEMIC YEAR: {xml_escape(year_name)}")
    banner_tbl = Table(
        [[Paragraph(" &nbsp;|&nbsp; ".join(banner_parts), style_exam)]],
        colWidths=[182 * mm],
    )
    banner_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), NAVY),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ])
    )
    story.append(banner_tbl)
    story.append(Spacer(1, 5))

    class_sec = paper.class_name
    if paper.section_name:
        class_sec = f"{paper.class_name} - {paper.section_name}"

    meta_items = [
        f"<b>Subject:</b> {xml_escape(paper.subject)}",
        f"<b>Class &amp; Section:</b> {xml_escape(class_sec)}",
        f"<b>Time Allowed:</b> {xml_escape(paper.time_allowed or '-')} &nbsp;|&nbsp; <b>Max. Marks:</b> {paper.max_marks}",
        f"<b>Date:</b> {xml_escape(paper.exam_date_text or '____ / ____ / ______')}",
    ]
    for hf in header_fields:
        if hf.is_active:
            meta_items.append(f"<b>{xml_escape(hf.label)}:</b> {xml_escape(hf.default_value)}")

    if len(meta_items) % 2 == 1:
        meta_items.append("")

    meta_rows = []
    for idx in range(0, len(meta_items), 2):
        meta_rows.append([
            Paragraph(meta_items[idx], style_cell),
            Paragraph(meta_items[idx + 1], style_cell),
        ])

    meta_tbl = Table(meta_rows, colWidths=[93 * mm, 89 * mm])
    meta_tbl.setStyle(
        TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.9, NAVY),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
            ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    story.append(meta_tbl)
    story.append(Spacer(1, 5))

    if paper.instructions and paper.instructions.strip():
        instr_html = "<br/>".join(xml_escape(ln) for ln in paper.instructions.splitlines() if ln.strip())
        story.append(Paragraph(f"<b>General Instructions:</b><br/>{instr_html}", style_instr))
        story.append(Spacer(1, 5))

    story.append(HRFlowable(width="100%", thickness=1, color=NAVY, spaceAfter=7))

    q_counter = 1
    for sec in paper.sections:
        sec_total = sum(it.marks for it in sec.items)
        sec_summary = f"{len(sec.items)} x {sec.marks_per_question} = {sec_total} Marks"
        sec_tbl = Table(
            [[Paragraph(xml_escape(sec.title), style_sec), Paragraph(sec_summary, style_sec_marks)]],
            colWidths=[134 * mm, 48 * mm],
        )
        sec_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
                ("LINEABOVE", (0, 0), (-1, 0), 0.8, NAVY),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ])
        )
        story.append(sec_tbl)
        story.append(Spacer(1, 5))

        for item in sec.items:
            q_escaped = xml_escape(item.question_text).replace("\n", "<br/>")
            if item.or_question_text and item.or_question_text.strip():
                or_escaped = xml_escape(item.or_question_text).replace("\n", "<br/>")
                row_a = Table(
                    [[Paragraph(f"<b>{q_counter}. a)</b> {q_escaped}", style_q), Paragraph(f"<b>[{item.marks} M]</b>", style_sec_marks)]],
                    colWidths=[164 * mm, 18 * mm],
                )
                row_a.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
                story.append(row_a)
                story.append(Paragraph("— OR —", style_or))
                row_b = Table(
                    [[Paragraph(f"<b>&nbsp;&nbsp;&nbsp;&nbsp;b)</b> {or_escaped}", style_q), Paragraph("", style_sec_marks)]],
                    colWidths=[164 * mm, 18 * mm],
                )
                row_b.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
                story.append(row_b)
            else:
                row = Table(
                    [[Paragraph(f"<b>{q_counter}.</b> {q_escaped}", style_q), Paragraph(f"<b>[{item.marks} M]</b>", style_sec_marks)]],
                    colWidths=[164 * mm, 18 * mm],
                )
                row.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2)]))
                story.append(row)
            q_counter += 1
        story.append(Spacer(1, 6))

    doc.build(story, onFirstPage=draw_page_chrome, onLaterPages=draw_page_chrome)
    buf.seek(0)
    return buf


def build_question_paper_pdf_response(paper: QuestionPaper):
    """Build and stream a Flask send_file PDF response for a saved QuestionPaper."""
    from flask import current_app, send_file
    from models import SiteSettings
    from seed import DEFAULT_SETTINGS

    settings = dict(DEFAULT_SETTINGS)
    settings.update(SiteSettings.get_all_dict())
    header_fields = QuestionPaperHeaderField.query.order_by(
        QuestionPaperHeaderField.sort_order.asc(), QuestionPaperHeaderField.id.asc()
    ).all()
    logo_path = os.path.join(current_app.root_path, "static", "images", "school-logo.png")
    pdf_buf = generate_question_paper_pdf(paper, settings, header_fields, logo_path=logo_path)

    safe_subj = re.sub(r"[^A-Za-z0-9_-]+", "_", paper.subject).strip("_") or "Subject"
    safe_cls = re.sub(r"[^A-Za-z0-9_-]+", "_", paper.class_name).strip("_") or "Class"
    download_name = f"QuestionPaper_{safe_cls}_{safe_subj}.pdf"
    return send_file(
        pdf_buf,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=download_name,
    )
