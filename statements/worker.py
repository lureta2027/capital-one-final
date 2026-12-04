from datetime import datetime, timezone
from io import BytesIO
import os
import sys
from xml.sax.saxutils import escape

import boto3
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def money(cents):
    value = abs(cents)
    return f"{'-' if cents < 0 else ''}${value // 100:,}.{value % 100:02d}"


def render(account, first, last, rows, omitted, captured_at):
    output = BytesIO()
    blue = colors.HexColor("#004977")
    styles = getSampleStyleSheet()
    title = ParagraphStyle("StatementTitle", parent=styles["Title"], textColor=blue, alignment=0)
    heading = ParagraphStyle("StatementHeading", parent=styles["Heading2"], textColor=blue)
    right = ParagraphStyle("Amount", parent=styles["BodyText"], alignment=TA_RIGHT)
    story = [
        Paragraph("Bank statement", title),
        Paragraph(f"{first:%B %d, %Y} through {last:%B %d, %Y} (UTC)", styles["BodyText"]),
        Spacer(1, 16),
        Paragraph(escape(account["accountName"]), heading),
        Paragraph(escape(account["fullName"]), styles["BodyText"]),
        Paragraph(f"Current available balance: <b>{money(int(account['balanceCents']))}</b>", styles["BodyText"]),
        Paragraph(f"Balance captured {captured_at:%Y-%m-%d %H:%M UTC}.", styles["BodyText"]),
        Paragraph("Historical opening and closing balances are unavailable.", styles["BodyText"]),
        Spacer(1, 16),
        Paragraph("Recorded transactions", heading),
    ]
    if rows:
        table_rows = [["Date (UTC)", "Transaction type", "Amount (USD)"]]
        for occurred, _, kind, cents in rows:
            signed_cents = -abs(cents) if kind == "WITHDRAWAL" else cents
            table_rows.append([
                occurred.strftime("%Y-%m-%d"),
                Paragraph(escape(kind.replace("_", " ").title()), styles["BodyText"]),
                Paragraph(money(signed_cents), right),
            ])
        table = Table(table_rows, colWidths=[106, 250, 148], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), blue),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ALIGN", (-1, 0), (-1, 0), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef4f8")]),
        ]))
        story.append(table)
    else:
        story.append(Paragraph("No transactions are recorded for this account in the selected period.", styles["BodyText"]))
    if omitted:
        story.append(Paragraph(
            f"{omitted} account event(s) could not be dated or had an unavailable amount.",
            styles["BodyText"],
        ))

    def decorate(canvas, document):
        width, height = document.pagesize
        canvas.setFillColor(blue)
        canvas.setFont("Helvetica-Bold", 11)
        canvas.drawString(54, height - 38, "Capital One Banking Demo")
        canvas.setStrokeColor(colors.HexColor("#d12b42"))
        canvas.line(54, height - 46, width - 54, height - 46)
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(width - 54, 32, f"Page {document.page}")

    SimpleDocTemplate(
        output, pagesize=(612, 792), title="Bank statement", author="Capital One Banking Demo",
        leftMargin=54, rightMargin=54, topMargin=65, bottomMargin=55,
    ).build(story, onFirstPage=decorate, onLaterPages=decorate)
    return output.getvalue()


def main(subject, account_id, start, end, job_id):
    from data import Accounts, job_prefix, period

    first, last = period(start, end)
    prefix = job_prefix(subject, job_id)
    accounts = Accounts(boto3.resource("dynamodb"))
    account = accounts.account(subject, account_id)
    if account is None:
        raise ValueError("Account unavailable")
    captured_at = datetime.now(timezone.utc)
    rows, omitted = accounts.history(subject, account_id, first, last)
    boto3.client("s3").put_object(
        Bucket=os.environ["STATEMENT_BUCKET"], Key=f"{prefix}.pdf",
        Body=render(account, first, last, rows, omitted, captured_at),
        ContentType="application/pdf",
        ContentDisposition=f'attachment; filename="bank-statement-{start}-to-{end}.pdf"',
        CacheControl="private, no-store",
    )
    print(f"Statement job {job_id} completed", flush=True)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception as error:
        print(f"Statement generation failed ({type(error).__name__})", file=sys.stderr, flush=True)
        sys.exit(1)
