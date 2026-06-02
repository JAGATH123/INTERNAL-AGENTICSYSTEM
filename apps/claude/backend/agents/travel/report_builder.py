"""
agents/travel/report_builder.py
────────────────────────────────
Generates a PDF price comparison report using ReportLab.
Falls back to a plain-text stub if ReportLab is not installed.
"""
import os
from datetime import datetime

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph,
        Spacer, HRFlowable,
    )
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    _REPORTLAB_AVAILABLE = True
except ImportError:
    _REPORTLAB_AVAILABLE = False
    print("[report_builder] WARNING: reportlab not installed. PDF generation disabled. "
          "Install with: pip install reportlab")


REPORTS_DIR = os.path.join(
    os.path.dirname(__file__), "..", "..", "..", "..", "reports"
)
os.makedirs(REPORTS_DIR, exist_ok=True)

if _REPORTLAB_AVAILABLE:
    LOF_DARK  = colors.HexColor("#003366")
    LOF_GREEN = colors.HexColor("#76B900")
    LOF_LIGHT = colors.HexColor("#E8F0F8")
    LOF_RED   = colors.HexColor("#CC0000")


def generate_comparison_report(
    travel_details: dict,
    online_result:  dict,
    agency_quotes:  list[dict],
    recommendation: str,
    run_id:         str,
) -> str:
    """
    Generates a PDF comparison report.
    Returns the file path.
    Falls back to a plain-text summary if ReportLab is not available.
    """
    filename  = f"travel_comparison_{run_id[:8]}.pdf"
    filepath  = os.path.join(REPORTS_DIR, filename)

    if not _REPORTLAB_AVAILABLE:
        # Plain-text fallback so the graph doesn't crash without reportlab
        txt_path = filepath.replace(".pdf", ".txt")
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(f"LOF Travel Desk - Price Comparison Report\n")
            f.write(f"Generated: {datetime.now().strftime('%d %b %Y %H:%M')}\n\n")
            f.write(f"Employee: {travel_details.get('employee_name')}\n")
            f.write(f"Route: {travel_details.get('travel_from')} -> {travel_details.get('travel_to')}\n")
            f.write(f"Online price: INR {online_result.get('price', 0):,.0f}\n")
            f.write(f"Recommendation: {recommendation}\n")
        print(f"[report_builder] Plain-text report saved (no PDF): {txt_path}")
        return txt_path

    doc    = SimpleDocTemplate(filepath, pagesize=A4,
                               leftMargin=2*cm, rightMargin=2*cm,
                               topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story  = []

    # ── Header ────────────────────────────────────────────────────────────────
    header_style = ParagraphStyle(
        "header", parent=styles["Title"],
        textColor=LOF_DARK, fontSize=18, spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "sub", parent=styles["Normal"],
        textColor=colors.grey, fontSize=10, spaceAfter=12,
    )
    story.append(Paragraph("LOF Travel Desk — Price Comparison Report", header_style))
    story.append(Paragraph(f"Generated: {datetime.now().strftime('%d %b %Y %H:%M')}", sub_style))
    story.append(HRFlowable(width="100%", thickness=2, color=LOF_DARK))
    story.append(Spacer(1, 0.4*cm))

    # ── Trip Details ──────────────────────────────────────────────────────────
    section_style = ParagraphStyle(
        "section", parent=styles["Heading2"],
        textColor=LOF_DARK, fontSize=12, spaceBefore=8, spaceAfter=4,
    )
    story.append(Paragraph("Trip Details", section_style))

    route     = f"{travel_details['travel_from']} → {travel_details['travel_to']}"
    trip_data = [
        ["Employee",       travel_details.get("employee_name", "-")],
        ["Department",     travel_details.get("department", "-")],
        ["Route",          route],
        ["Travel Type",    travel_details.get("travel_type", "-").title()],
        ["Class",          travel_details.get("travel_class", "-").title()],
        ["Departure Date", travel_details.get("departure_date", "-")],
        ["Return Date",    travel_details.get("return_date", "-")],
        ["Purpose",        travel_details.get("purpose", "-")],
    ]
    trip_table = Table(trip_data, colWidths=[5*cm, 11*cm])
    trip_table.setStyle(TableStyle([
        ("BACKGROUND",  (0, 0), (0, -1), LOF_LIGHT),
        ("FONTNAME",    (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE",    (0, 0), (-1, -1), 9),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, LOF_LIGHT]),
        ("GRID",        (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING",(0, 0), (-1, -1), 8),
        ("TOPPADDING",  (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",(0,0), (-1, -1), 5),
    ]))
    story.append(trip_table)
    story.append(Spacer(1, 0.5*cm))

    # ── Price Comparison ──────────────────────────────────────────────────────
    story.append(Paragraph("Price Comparison", section_style))

    online_price = online_result.get("price", 0)
    headers = ["Source", "Quote (₹)", "Credit Terms", "Saving vs Online", "Status"]
    rows    = [headers]

    # Online row
    rows.append([
        f"Online ({online_result.get('source','')}) — {online_result.get('airline','')}",
        f"₹{online_price:,.0f}",
        "Pay immediately",
        "—",
        "Available",
    ])

    best_price  = online_price
    best_agency = None

    for q in agency_quotes:
        if not q.get("quote_received"):
            rows.append([q.get("agency_name", "-"), "—", "—", "—", "No quote"])
            continue
        amt      = float(q.get("quote_amount", 0))
        saving   = online_price - amt
        credit   = f"{q.get('credit_days', 30)} days"
        saving_s = f"₹{saving:,.0f}" if saving > 0 else f"-₹{abs(saving):,.0f}"
        rows.append([
            q.get("agency_name", "-"),
            f"₹{amt:,.0f}",
            credit,
            saving_s,
            "Quote received",
        ])
        if amt < best_price:
            best_price  = amt
            best_agency = q.get("agency_name")

    col_w = [6*cm, 2.5*cm, 2.5*cm, 3*cm, 3*cm]
    comp_table = Table(rows, colWidths=col_w)

    style_cmds = [
        ("BACKGROUND",   (0, 0), (-1, 0), LOF_DARK),
        ("TEXTCOLOR",    (0, 0), (-1, 0), colors.white),
        ("FONTNAME",     (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",     (0, 0), (-1, -1), 8.5),
        ("GRID",         (0, 0), (-1, -1), 0.5, colors.lightgrey),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, LOF_LIGHT]),
        ("LEFTPADDING",  (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING",   (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 5),
    ]

    # Highlight best price row
    for i, row in enumerate(rows[1:], start=1):
        if best_agency and best_agency in str(row[0]):
            style_cmds.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#E8F5E9")))
            style_cmds.append(("FONTNAME",   (0, i), (-1, i), "Helvetica-Bold"))

    comp_table.setStyle(TableStyle(style_cmds))
    story.append(comp_table)
    story.append(Spacer(1, 0.5*cm))

    # ── Recommendation ────────────────────────────────────────────────────────
    story.append(Paragraph("Agent Recommendation", section_style))

    saving_amount = online_price - best_price if best_agency else 0
    if best_agency and saving_amount > 0:
        rec_text = (
            f"<b>Recommended: {best_agency}</b><br/>"
            f"Saves <b>₹{saving_amount:,.0f}</b> vs online price "
            f"+ deferred payment advantage (credit terms apply).<br/>"
            f"Online booking requires immediate payment of ₹{online_price:,.0f}."
        )
        rec_color = LOF_GREEN
    else:
        rec_text  = (
            f"<b>Recommended: Online Booking</b><br/>"
            f"Online price (₹{online_price:,.0f}) is competitive. "
            f"No agency quote is cheaper at this time."
        )
        rec_color = LOF_DARK

    rec_style = ParagraphStyle(
        "rec", parent=styles["Normal"],
        fontSize=10, leading=16,
        leftIndent=10, rightIndent=10,
    )
    story.append(Paragraph(rec_text, rec_style))
    story.append(Spacer(1, 0.5*cm))

    # ── Footer ────────────────────────────────────────────────────────────────
    story.append(HRFlowable(width="100%", thickness=1, color=colors.lightgrey))
    footer_style = ParagraphStyle(
        "footer", parent=styles["Normal"],
        textColor=colors.grey, fontSize=8, alignment=TA_CENTER,
    )
    story.append(Paragraph(
        f"LOF Internal Platform — Travel Desk Agent | Run ID: {run_id} | "
        f"This report is auto-generated and requires management approval before booking.",
        footer_style,
    ))

    doc.build(story)
    print(f"[report_builder] Report saved: {filepath}")
    return filepath
