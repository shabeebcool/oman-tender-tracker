import html
import os
import re
import smtplib
from email.message import EmailMessage
import requests
from bs4 import BeautifulSoup

SOURCES = {
    "Floated Tenders": "https://etendering.tenderboard.gov.om/product/publicDash?viewFlag=NewTenders",
    "Opened Tenders": "https://etendering.tenderboard.gov.om/product/publicDash?viewFlag=InProcessTenders",
    "Awarded Tenders": "https://etendering.tenderboard.gov.om/product/CompletedTendersForPublic",
    "Cancelled Tenders": "https://etendering.tenderboard.gov.om/product/CanceledTendersForPublic",
    "Sub Contract Tenders": "https://etendering.tenderboard.gov.om/product/publicDash?viewFlag=SubContractTenders&statusFlag=NewTenders",
}

TENDER_REF_PATTERN = re.compile(
    r"\b\d+/\d{4}/[A-Z0-9]+(?:/[A-Z0-9]+)*(?:-[A-Z0-9]+)*\b"
)

CHALLENGE_MARKERS = (
    "captcha",
    "challenge-platform",
    "cf-browser-verification",
    "access denied",
    "security check",
    "enable javascript",
)


def fetch_section_refs(section, url):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
    }
    resp = requests.get(url, headers=headers, timeout=30)
    status = resp.status_code
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else "(no title)"
    blocked = any(m in resp.text.lower() for m in CHALLENGE_MARKERS)

    all_rows = soup.find_all("tr")
    refs = []

    for row in all_rows:
        if row.find(["select", "option", "optgroup", "table"]):
            continue

        text = " ".join(row.get_text(" ", strip=True).split())
        if not text or "select ministry" in text.lower():
            continue

        refs.extend(TENDER_REF_PATTERN.findall(text))

    deduped = list(dict.fromkeys(refs))
    print(
        f"[{section}] HTTP={status} title={title!r} "
        f"tr_count={len(all_rows)} refs={len(deduped)} possible_block={blocked}"
    )
    return deduped


def build_plain_text(sections):
    lines = []
    for section, refs in sections.items():
        lines.append(f"=== {section} ===")
        if refs:
            lines.extend(f"- {r}" for r in refs)
        else:
            lines.append("no matching tenders today")
        lines.append("")
    return "\n".join(lines).strip()


def build_html(sections):
    blocks = [
        "<html><body style='font-family:Arial,sans-serif;color:#222;'>",
        "<h2>One-Run Tender Ref Diagnostic (No Keyword Filter)</h2>",
    ]
    for section, refs in sections.items():
        blocks.append(f"<h3 style='margin-top:20px;'>{html.escape(section)}</h3>")
        if refs:
            blocks.append(
                "<table border='1' cellpadding='6' cellspacing='0' "
                "style='border-collapse:collapse;width:100%;max-width:600px;'>"
                "<tr style='background:#f2f4f7;text-align:left;'>"
                "<th>Tender Reference</th></tr>"
            )
            for ref in refs:
                blocks.append(f"<tr><td>{html.escape(ref)}</td></tr>")
            blocks.append("</table>")
        else:
            blocks.append("<p><em>no matching tenders today</em></p>")
    blocks.append("</body></html>")
    return "".join(blocks)


def send_email(sections):
    gmail_user = os.environ["GMAIL_USER"]
    app_password = os.environ["GMAIL_APP_PASSWORD"]
    to_email = os.environ["TO_EMAIL"]

    msg = EmailMessage()
    msg["Subject"] = "Oman Tenders | One-Run Diagnostic (All Reference Codes)"
    msg["From"] = gmail_user
    msg["To"] = to_email
    msg.set_content(build_plain_text(sections))
    msg.add_alternative(build_html(sections), subtype="html")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(gmail_user, app_password)
        smtp.send_message(msg)


def main():
    sections = {}
    for section, url in SOURCES.items():
        try:
            sections[section] = fetch_section_refs(section, url)
        except Exception as exc:
            print(f"[{section}] FAILED: {exc}")
            sections[section] = []

    send_email(sections)


if __name__ == "__main__":
    main()
