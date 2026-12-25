import html
import json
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

KEYWORDS = [
    "landscap",
    "garden",
    "playground",
    "excavat",
    "backfill",
    "level",
    "compact",
    "turf",
    "irrigat",
    "mow",
    "prun",
    "horticultur",
    "tree",
    "sur",
    "sharqiyah",
]

TENDER_REF_PATTERN = re.compile(
    r"\b\d+/\d{4}/[A-Z0-9]+(?:/[A-Z0-9]+)*(?:-[A-Z0-9]+)*\b"
)
SEEN_FILE = "seen_tenders.json"

CHALLENGE_MARKERS = (
    "captcha",
    "challenge-platform",
    "cf-browser-verification",
    "access denied",
    "security check",
    "enable javascript",
)


def load_seen():
    if not os.path.exists(SEEN_FILE):
        return {k: [] for k in SOURCES}
    with open(SEEN_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        migrated = {k: [] for k in SOURCES}
        migrated["Floated Tenders"] = list(dict.fromkeys(data))
        return migrated
    for k in SOURCES:
        data.setdefault(k, [])
    return data


def save_seen(data):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def fetch_section_matches(section, url):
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

    body_low = resp.text.lower()
    blocked = any(marker in body_low for marker in CHALLENGE_MARKERS)

    soup = BeautifulSoup(resp.text, "html.parser")
    all_rows = soup.find_all("tr")
    matches = []

    for row in all_rows:
        if row.find(["select", "option", "optgroup", "table"]):
            continue

        text = " ".join(row.get_text(" ", strip=True).split())
        if not text or "select ministry" in text.lower():
            continue

        refs = TENDER_REF_PATTERN.findall(text)
        if not refs:
            continue

        low = text.lower()
        matched_kws = [k for k in KEYWORDS if k in low]
        if matched_kws:
            for ref in refs:
                matches.append({
                    "ref": ref,
                    "keywords": ", ".join(sorted(set(matched_kws))),
                })

    deduped = {}
    for item in matches:
        deduped.setdefault(item["ref"], item)
    result = list(deduped.values())

    print(
        f"[{section}] HTTP={status} tr_count={len(all_rows)} "
        f"matches={len(result)} possible_block={blocked}"
    )
    return result


def build_subject():
    return "Oman Tenders | landscaping, playgrounds, earthworks, irrigation, Sur, Sharqiyah"


def build_plain_text(sections_new):
    lines = []
    for section, items in sections_new.items():
        lines.append(f"=== {section} ===")
        if items:
            for row in items:
                lines.append(f"- {row['ref']} ({row['keywords']})")
        else:
            lines.append("no matching tenders today")
        lines.append("")
    return "\n".join(lines).strip()


def build_html(sections_new):
    blocks = [
        "<html><body style='font-family:Arial,sans-serif;color:#222;'>",
        "<h2>Daily Oman Tender Tracker</h2>",
    ]
    for section, items in sections_new.items():
        blocks.append(f"<h3 style='margin-top:20px;'>{html.escape(section)}</h3>")
        if items:
            blocks.append(
                "<table border='1' cellpadding='6' cellspacing='0' "
                "style='border-collapse:collapse;width:100%;max-width:720px;'>"
                "<tr style='background:#f2f4f7;text-align:left;'>"
                "<th>Tender Reference</th><th>Matched Keywords</th></tr>"
            )
            for row in items:
                blocks.append(
                    f"<tr><td>{html.escape(row['ref'])}</td>"
                    f"<td>{html.escape(row['keywords'])}</td></tr>"
                )
            blocks.append("</table>")
        else:
            blocks.append("<p><em>no matching tenders today</em></p>")
    blocks.append("</body></html>")
    return "".join(blocks)


def send_email(sections_new):
    gmail_user = os.environ["GMAIL_USER"]
    app_password = os.environ["GMAIL_APP_PASSWORD"]
    to_email = os.environ["TO_EMAIL"]

    msg = EmailMessage()
    msg["Subject"] = build_subject()
    msg["From"] = gmail_user
    msg["To"] = to_email
    msg.set_content(build_plain_text(sections_new))
    msg.add_alternative(build_html(sections_new), subtype="html")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(gmail_user, app_password)
        smtp.send_message(msg)


def main():
    seen = load_seen()
    sections_new = {}
    changed = False

    for section, url in SOURCES.items():
        try:
            found = fetch_section_matches(section, url)
        except Exception as exc:
            print(f"[{section}] FAILED: {exc}")
            found = []

        seen_set = set(seen.get(section, []))
        new_items = [item for item in found if item["ref"] not in seen_set]
        sections_new[section] = new_items

        if new_items:
            seen[section] = list(dict.fromkeys(
                seen.get(section, []) + [i["ref"] for i in new_items]
            ))
            changed = True

    send_email(sections_new)
    if changed:
        save_seen(seen)


if __name__ == "__main__":
    main()
