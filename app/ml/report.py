"""PDF case report for Student Affairs (fpdf2)."""
from __future__ import annotations

import logging
import os
from datetime import datetime

from fpdf import FPDF

log = logging.getLogger(__name__)
HEADING = (44, 62, 105)


def transcribe(audio_path: str) -> str | None:
    """Optional speech-to-text via Google's Web Speech API (sends audio to Google)."""
    try:
        import speech_recognition as sr
    except ImportError:
        return None
    rec = sr.Recognizer()
    try:
        with sr.AudioFile(audio_path) as source:
            audio = rec.record(source)
        return rec.recognize_google(audio)
    except Exception as exc:  # network, unknown speech, unsupported file...
        log.warning("Transcription failed: %s", exc)
        return None


def _latin1(text) -> str:
    """Core PDF fonts are Latin-1 only; replace anything else instead of crashing."""
    return str(text if text is not None else "N/A").encode("latin-1", "replace").decode("latin-1")


def generate_report(*, student, complaint, detection, report_path: str,
                    transcript: str | None = None, logo_path: str | None = None) -> str:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_margins(left=15, top=10, right=15)
    pdf.set_auto_page_break(auto=True, margin=10)

    if logo_path and os.path.exists(logo_path):
        pdf.image(logo_path, x=(210 - 40) / 2, y=10, w=40)
        pdf.ln(22)

    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(0, 51, 102)
    pdf.cell(0, 8, "EMOTION DETECTION REPORT", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(5)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 5, f"Generated on: {datetime.now():%Y-%m-%d %H:%M}", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(10)

    def section(title: str) -> None:
        pdf.set_font("Helvetica", "B", 13)
        pdf.set_text_color(*HEADING)
        pdf.cell(0, 6, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(*HEADING)
        pdf.set_line_width(0.5)
        pdf.line(pdf.get_x(), pdf.get_y(), pdf.get_x() + 180, pdf.get_y())
        pdf.ln(6)
        pdf.set_text_color(0, 0, 0)

    def row(label: str, value) -> None:
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(85, 7, label)
        pdf.set_font("Helvetica", "", 11)
        pdf.cell(85, 7, _latin1(value), new_x="LMARGIN", new_y="NEXT")

    section("STUDENT INFORMATION")
    row("Full Name:", student.full_name)
    row("ID Number:", student.id_number)
    row("Gender:", student.gender)
    row("Academic Year:", student.academic_year)
    row("Department:", getattr(student.department, "dept_name", None))
    row("Phone:", student.phone)
    pdf.ln(8)

    section("COMPLAINT DETAILS")
    row("Complaint ID:", complaint.complaint_id)
    row("Submit Date:", complaint.submit_date.strftime("%Y-%m-%d %H:%M") if complaint.submit_date else None)
    row("Priority Level:", (complaint.priority_level or "").title())
    row("Primary Emotion:", (detection.primary_emo or "Unknown").title())
    pdf.ln(8)

    section("EMOTION ANALYSIS")
    pdf.set_fill_color(*HEADING)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(100, 8, "EMOTION", border=1, align="C", fill=True)
    pdf.cell(80, 8, "MODEL PROBABILITY", border=1, align="C", fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "", 10)
    emos = sorted((detection.detected_emos or {}).items(), key=lambda kv: kv[1], reverse=True)
    for i, (emo, p) in enumerate(emos):
        pdf.set_fill_color(*((245, 247, 255) if i % 2 == 0 else (255, 255, 255)))
        pdf.cell(100, 7, emo.title(), border="LR", align="C", fill=True)
        # Bug fixed: probabilities are 0-1, the original printed 0.93 as "0.9%".
        pdf.cell(80, 7, f"{float(p) * 100:.1f}%", border="LR", align="C", fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.cell(180, 0, "", border="T", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)

    section("AUDIO TRANSCRIPTION")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(60, 60, 60)
    pdf.multi_cell(0, 6, _latin1(transcript or "Transcription disabled or unavailable."))
    pdf.ln(5)

    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(120, 120, 120)
    pdf.multi_cell(0, 5, "Model output is a triage aid, not a clinical assessment. "
                         "Confidential - for Student Affairs use only.", align="C")

    os.makedirs(os.path.dirname(report_path) or ".", exist_ok=True)
    pdf.output(report_path)
    return report_path
