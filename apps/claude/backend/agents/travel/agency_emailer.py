"""
agents/travel/agency_emailer.py
────────────────────────────────
Composes and sends RFQ emails to registered travel agencies.
Uses the same SMTP config as the platform backend.
"""
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime, timedelta, timezone


SMTP_HOST = os.getenv("EMAIL_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("EMAIL_PORT", "587"))
SMTP_USER = os.getenv("EMAIL_USER", "")
SMTP_PASS = os.getenv("EMAIL_PASS", "")
FROM_NAME = "LOF Travel Desk Agent"


def _send_email(to: str, subject: str, html_body: str, text_body: str = ""):
    if not SMTP_USER or not SMTP_PASS:
        print(f"[agency_emailer] SMTP not configured - would send to {to}: {subject[:80]}")
        return True  # Graceful no-op in dev

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = f"{FROM_NAME} <{SMTP_USER}>"
    msg["To"]      = to

    if text_body:
        msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(SMTP_USER, [to], msg.as_string())
        return True
    except Exception as e:
        print(f"[agency_emailer] Email send failed to {to}: {e}")
        return False


def compose_rfq_email(agency: dict, travel_details: dict, deadline: datetime) -> tuple[str, str]:
    """Returns (subject, html_body) for the RFQ email."""
    route     = f"{travel_details['travel_from']} -> {travel_details['travel_to']}"
    dep_date  = travel_details["departure_date"]
    ret_date  = travel_details["return_date"]
    t_class   = travel_details["travel_class"].title()
    t_type    = travel_details["travel_type"].title()
    pax       = travel_details.get("pax", 1)
    deadline_str = deadline.strftime("%d %b %Y %H:%M IST")

    subject = f"RFQ: {t_type} Flight | {route} | {dep_date} | {t_class}"

    html = f"""
    <html><body style="font-family:Arial,sans-serif;color:#222;">
    <p>Dear <strong>{agency.get('contact_person', 'Travel Manager')}</strong>,</p>

    <p>LOF Internal Travel Desk requests your best fare for the following travel requirement:</p>

    <table border="1" cellpadding="8" cellspacing="0" style="border-collapse:collapse;width:100%;max-width:600px;">
      <tr style="background:#003366;color:#fff;">
        <th colspan="2">Travel Request Details</th>
      </tr>
      <tr><td><strong>Route</strong></td><td>{route}</td></tr>
      <tr><td><strong>Travel Type</strong></td><td>{t_type}</td></tr>
      <tr><td><strong>Departure Date</strong></td><td>{dep_date}</td></tr>
      <tr><td><strong>Return Date</strong></td><td>{ret_date}</td></tr>
      <tr><td><strong>Class</strong></td><td>{t_class}</td></tr>
      <tr><td><strong>Passengers</strong></td><td>{pax}</td></tr>
    </table>

    <p style="margin-top:20px;">
      Please share your <strong>best available fare</strong> including:
    </p>
    <ul>
      <li>Total ticket cost (per person)</li>
      <li>Airline and flight number</li>
      <li>Departure and arrival times</li>
      <li>Baggage allowance</li>
      <li>Any service charges</li>
    </ul>

    <p>
      <strong style="color:#c00;">Quote Deadline: {deadline_str}</strong><br/>
      Quotes received after the deadline will not be considered for this booking.
    </p>

    <p>Please reply to this email with your quote.</p>

    <p>Regards,<br/>
    <strong>LOF Travel Desk Agent</strong><br/>
    Lab of Future (LOF) Internal Platform</p>
    </body></html>
    """
    return subject, html


def send_rfq_to_agencies(agencies: list[dict], travel_details: dict, run_id: str) -> list[str]:
    """
    Send RFQ emails to all active agencies.
    Returns list of agency UUIDs successfully emailed.
    """
    deadline    = datetime.now(timezone.utc) + timedelta(hours=24)
    emailed_ids = []

    for agency in agencies:
        subject, html = compose_rfq_email(agency, travel_details, deadline)
        success = _send_email(
            to=agency["contact_email"],
            subject=subject,
            html_body=html,
        )
        if success:
            emailed_ids.append(str(agency["id"]))
            print(f"[agency_emailer] RFQ sent to {agency['name']} <{agency['contact_email']}>")

    return emailed_ids


def send_budget_override_request(
    hr_email: str,
    travel_details: dict,
    budget_limit: float,
    estimated_cost: float,
    overage: float,
    approval_id: str,
    portal_url: str = "",
) -> bool:
    if not portal_url:
        portal_url = os.getenv("PORTAL_URL", "http://localhost:3001")
    """Email HR asking them to fill in the reason for budget override."""
    employee  = travel_details.get("employee_name", "Employee")
    route     = f"{travel_details['travel_from']} -> {travel_details['travel_to']}"
    dep_date  = travel_details["departure_date"]
    approve_link = f"{portal_url}/agent-dashboard?approval={approval_id}"

    subject = f"Action Required: Budget Override - {employee} | {route}"
    html = f"""
    <html><body style="font-family:Arial,sans-serif;color:#222;">
    <h2 style="color:#c00;">⚠️ Travel Budget Exceeded</h2>

    <table border="1" cellpadding="8" cellspacing="0" style="border-collapse:collapse;width:100%;max-width:600px;">
      <tr style="background:#c00;color:#fff;"><th colspan="2">Budget Overage Details</th></tr>
      <tr><td><strong>Employee</strong></td><td>{employee}</td></tr>
      <tr><td><strong>Route</strong></td><td>{route}</td></tr>
      <tr><td><strong>Departure</strong></td><td>{dep_date}</td></tr>
      <tr><td><strong>Monthly Budget Limit</strong></td><td>₹{budget_limit:,.0f}</td></tr>
      <tr><td><strong>Estimated Ticket Cost</strong></td><td>₹{estimated_cost:,.0f}</td></tr>
      <tr><td><strong>Overage Amount</strong></td><td style="color:#c00;"><strong>₹{overage:,.0f}</strong></td></tr>
    </table>

    <p style="margin-top:20px;">
      Please review this request and provide a <strong>business justification</strong>
      for the budget overage before forwarding to Admin for approval.
    </p>

    <p>
      <a href="{approve_link}"
         style="background:#003366;color:#fff;padding:10px 20px;text-decoration:none;border-radius:4px;">
        Review &amp; Add Justification →
      </a>
    </p>

    <p>Regards,<br/><strong>LOF Travel Desk Agent</strong></p>
    </body></html>
    """
    return _send_email(hr_email, subject, html)


def send_comparison_report_to_management(
    mgmt_emails: list[str],
    comparison: dict,
    travel_details: dict,
    approval_id: str,
    report_path: str,
    portal_url: str = "",
) -> bool:
    if not portal_url:
        portal_url = os.getenv("PORTAL_URL", "http://localhost:3001")
    """Email management the price comparison report for vendor decision."""
    employee = travel_details.get("employee_name", "Employee")
    route    = f"{travel_details['travel_from']} -> {travel_details['travel_to']}"
    dep_date = travel_details["departure_date"]
    approve_link = f"{portal_url}/agent-dashboard?approval={approval_id}"

    online_price = comparison.get("online_price", 0)
    best_agency  = comparison.get("best_quote", {})
    agency_price = best_agency.get("quote_amount", 0)
    saving       = comparison.get("saving_vs_online", 0)
    rec          = comparison.get("recommendation", "online")

    # Build agency rows
    agency_rows = ""
    for q in comparison.get("agency_quotes", []):
        if q.get("quote_received"):
            agency_rows += f"""
            <tr>
              <td>{q['agency_name']}</td>
              <td>₹{q['quote_amount']:,.0f}</td>
              <td>{q['credit_days']} days</td>
              <td>₹{max(0, online_price - q['quote_amount']):,.0f}</td>
            </tr>"""
        else:
            agency_rows += f"<tr><td>{q['agency_name']}</td><td colspan='3' style='color:#999;'>No quote received</td></tr>"

    subject = f"Action Required: Vendor Selection - {employee} | {route} | {dep_date}"
    html = f"""
    <html><body style="font-family:Arial,sans-serif;color:#222;">
    <h2 style="color:#003366;">✈️ Travel Booking — Price Comparison Report</h2>

    <table border="1" cellpadding="8" cellspacing="0" style="border-collapse:collapse;width:100%;max-width:600px;">
      <tr style="background:#003366;color:#fff;"><th colspan="2">Trip Details</th></tr>
      <tr><td><strong>Employee</strong></td><td>{employee}</td></tr>
      <tr><td><strong>Route</strong></td><td>{route}</td></tr>
      <tr><td><strong>Departure</strong></td><td>{dep_date}</td></tr>
      <tr><td><strong>Online Price</strong></td><td><strong>₹{online_price:,.0f}</strong> (pay immediately)</td></tr>
    </table>

    <h3 style="margin-top:20px;">Agency Quotes</h3>
    <table border="1" cellpadding="8" cellspacing="0" style="border-collapse:collapse;width:100%;max-width:600px;">
      <tr style="background:#f0f0f0;">
        <th>Agency</th><th>Quote</th><th>Credit Terms</th><th>Saving vs Online</th>
      </tr>
      {agency_rows}
    </table>

    <p style="margin-top:20px;padding:12px;background:#e8f5e9;border-left:4px solid #4caf50;">
      <strong>Agent Recommendation:</strong> {rec}<br/>
      Estimated saving: <strong>₹{saving:,.0f}</strong>
      {' + credit advantage (deferred payment)' if rec != 'online' else ''}
    </p>

    <p>Please select your preferred option:</p>
    <p>
      <a href="{approve_link}"
         style="background:#003366;color:#fff;padding:10px 20px;text-decoration:none;border-radius:4px;">
        Review &amp; Select Vendor →
      </a>
    </p>

    <p>Regards,<br/><strong>LOF Travel Desk Agent</strong></p>
    </body></html>
    """

    success = True
    for email in mgmt_emails:
        ok = _send_email(email, subject, html)
        success = success and ok
    return success
