"""CSV and PDF report renderers."""
import csv
import io
from datetime import datetime

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

MAROON = colors.HexColor("#800000")
DARK_MAROON = colors.HexColor("#500000")
GOLD = colors.HexColor("#D4AF37")
LIGHT = colors.HexColor("#F5F5F5")


def csv_response(filename, headers, rows):
    response = HttpResponse(content_type="text/csv")
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    response["Content-Disposition"] = f'attachment; filename="{filename}-{stamp}.csv"'
    writer = csv.writer(response)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return response


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.grey)
    canvas.drawString(15 * mm, 10 * mm,
                      "CSAP LIBRIX — Colegio de San Antonio de Padua")
    canvas.drawRightString(doc.pagesize[0] - 15 * mm, 10 * mm,
                           f"Page {doc.page} · Generated "
                           f"{timezone.localtime():%b %d, %Y %I:%M %p}")
    canvas.restoreState()


def pdf_response(filename, title, headers, rows, subtitle="", orientation="portrait"):
    """Build a branded PDF report and return it as an HttpResponse."""
    buffer = io.BytesIO()
    pagesize = landscape(A4) if orientation == "landscape" else A4
    doc = SimpleDocTemplate(
        buffer, pagesize=pagesize,
        leftMargin=14 * mm, rightMargin=14 * mm,
        topMargin=14 * mm, bottomMargin=18 * mm,
        title=title, author="CSAP LIBRIX",
    )
    styles = getSampleStyleSheet()
    heading = ParagraphStyle(
        "CSAPHeading", parent=styles["Heading1"], fontName="Helvetica-Bold",
        fontSize=15, textColor=MAROON, spaceAfter=2,
    )
    small = ParagraphStyle(
        "CSAPSmall", parent=styles["Normal"], fontSize=9, textColor=colors.black,
    )
    muted = ParagraphStyle(
        "CSAPMuted", parent=styles["Normal"], fontSize=8, textColor=colors.grey,
    )

    story = []
    logo_path = settings.BASE_DIR / "static" / "images" / "csap-logo.png"
    header_cells = []
    if logo_path.exists():
        header_cells.append(Image(str(logo_path), width=20 * mm, height=20 * mm))
    text_block = [
        Paragraph("COLEGIO DE SAN ANTONIO DE PADUA", small),
        Paragraph(title, heading),
        Paragraph(subtitle or "CSAP LIBRIX Library Report", muted),
    ]
    header_cells.append(text_block)
    header_table = Table([header_cells], colWidths=[24 * mm, None])
    header_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 1.2, MAROON),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 8))

    table_data = [[Paragraph(f"<b>{h}</b>", small) for h in headers]]
    for row in rows:
        table_data.append([Paragraph("" if c is None else str(c), small) for c in row])
    if len(table_data) == 1:
        table_data.append([Paragraph("No records found for the selected filters.", small)]
                          + [""] * (len(headers) - 1))

    width = doc.width
    col_width = width / len(headers)
    table = Table(table_data, colWidths=[col_width] * len(headers), repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), MAROON),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CCCCCC")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(table)
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)

    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}-{stamp}.pdf"'
    return response
