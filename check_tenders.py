import json
import os
import re
import smtplib
from email.message import EmailMessage
import requests
from bs4 import BeautifulSoup

URL = "https://etendering.tenderboard.gov.om/product/publicDash?CTRL_STRDIRECTION=LTR&viewFlag=NewTenders"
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
TENDER_REF_PATTERN = re.compile(r"\b\d+/\d{4}/[A-Z0-9]+(?:/[A-Z0-9]+)*(?:-[A-Z0-9]+)*\b")
SEEN_FILE = "seen_tenders.json"


def load_seen():
    if not os.path.exists(SEEN_FILE):
        return []
    with open(SEEN_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_seen(items):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)


def fetch_matches():
    headers = {"User-Agent": "Mozilla/5.0"}
    resp = requests.get(URL, headers=headers, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    matches = []

    for row in soup.find_all("tr"):
        # Skip filter dropdowns, menus, and nested tables
        if row.find(["select", "option", "optgroup", "table"]):
            continue

        text = " ".join(row.get_text(" ", strip=True).split())
        if not text or "select ministry" in text.lower():
            continue

        refs = TENDER_REF_PATTERN.findall(text)
        if not refs:
            continue

        low = text.lower()
        if any(k in low for k in KEYWORDS):
            matches.extend(refs)

    return list(dict.fromkeys(matches))


def send_email(refs):
    gmail_user = os.environ["GMAIL_USER"]
    app_password = os.environ["GMAIL_APP_PASSWORD"]
    to_email = os.environ["TO_EMAIL"]

    msg = EmailMessage()
    msg["Subject"] = "Oman Tender Reference Numbers"
    msg["From"] = gmail_user
    msg["To"] = to_email
    body = "\n".join(refs) if refs else "no matching tenders today"
    msg.set_content(body)

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(gmail_user, app_password)
        smtp.send_message(msg)


def main():
    seen = load_seen()
    seen_set = set(seen)
    found = fetch_matches()
    new_refs = [r for r in found if r not in seen_set]

    send_email(new_refs)

    if new_refs:
        seen.extend(new_refs)
        save_seen(list(dict.fromkeys(seen)))


if __name__ == "__main__":
    main()
