"""
DRAMeXchange Daily Alert
Screenshots the DRAM Spot Price, Module Spot Price, and Flash Spot Price tables,
emails as a PDF every day at ~6 AM ET.
"""

import io
import os
import re
import smtplib
import time
from datetime import datetime
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import img2pdf
from PIL import Image
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright

SEND_RETRY_SECONDS = 600

SECTIONS = ["DRAM Spot Price", "Module Spot Price", "Flash Spot Price"]
PRICE = re.compile(r"\d+\.\d{2}")


def find_section(page, title):
    """Return the visible price block with this title.

    The titles also appear as hidden links in the navigation menu, so match only
    the title cell of a price table.
    """
    return page.locator("div.left_tab").filter(
        has=page.locator("td.title_left", has_text=title)
    ).filter(visible=True).first


def capture_tables(page):
    print("Loading DRAMeXchange page...")
    page.goto("https://www.dramexchange.com/", wait_until="domcontentloaded", timeout=60000)

    # Prices are loaded by AJAX after the page itself.
    sections = [find_section(page, title) for title in SECTIONS]
    for section in sections:
        expect(section).to_contain_text(PRICE, timeout=30000)
    page.wait_for_timeout(3000)

    boxes = [section.bounding_box() for section in sections]
    left = min(b["x"] for b in boxes) - 10
    top = min(b["y"] for b in boxes) - 10
    right = max(b["x"] + b["width"] for b in boxes) + 10
    bottom = max(b["y"] + b["height"] for b in boxes) + 10
    clip = {"x": left, "y": top, "width": right - left, "height": bottom - top}
    screenshot_bytes = page.screenshot(clip=clip, full_page=True)
    print(f"Screenshot captured ({int(clip['width'])}x{int(clip['height'])}px).")
    return screenshot_bytes


def capture_screenshot(attempts=3):
    """Capture the three spot price tables, or raise if they can't be found."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for attempt in range(1, attempts + 1):
                page = browser.new_page(viewport={"width": 1280, "height": 1800})
                try:
                    return capture_tables(page)
                except (PlaywrightError, AssertionError) as e:
                    if attempt == attempts:
                        raise RuntimeError("Price tables not found on DRAMeXchange; no email sent.") from e
                    print(f"Capture attempt {attempt} failed ({e}); retrying...")
                    time.sleep(10)
                finally:
                    page.close()
        finally:
            browser.close()


def convert_to_pdf(screenshot_bytes):
    """Convert screenshot to PDF."""
    img = Image.open(io.BytesIO(screenshot_bytes)).convert("RGB")
    img_bytes = io.BytesIO()
    img.save(img_bytes, format="PNG")
    img_bytes.seek(0)
    return img2pdf.convert(img_bytes.read())


def deliver(sender_email, app_password, recipient_email, msg):
    """Send via Gmail, retrying for up to SEND_RETRY_SECONDS.

    Gmail intermittently drops the connection during login, sometimes for more
    than a minute, so keep trying and alternate between its two SMTP ports.
    """
    deadline = time.monotonic() + SEND_RETRY_SECONDS
    attempt = 0
    while True:
        port = (587, 465)[attempt % 2]
        attempt += 1
        sent = False
        try:
            if port == 465:
                server = smtplib.SMTP_SSL("smtp.gmail.com", port, timeout=30)
            else:
                server = smtplib.SMTP("smtp.gmail.com", port, timeout=30)
            with server:
                if port == 587:
                    server.starttls()
                server.login(sender_email, app_password)
                server.sendmail(sender_email, recipient_email, msg.as_string())
                sent = True
        except (smtplib.SMTPException, OSError) as e:
            if not sent:
                bad_login = isinstance(e, smtplib.SMTPAuthenticationError) and e.smtp_code >= 500
                wait = min(10 * 2 ** (attempt - 1), 60)
                if bad_login or time.monotonic() + wait > deadline:
                    raise
                print(f"Send attempt {attempt} (port {port}) failed ({type(e).__name__}: {e}); retrying in {wait}s...")
                time.sleep(wait)
                continue
        print(f"Email sent to {recipient_email} (attempt {attempt}, port {port})")
        return


def send_email(pdf_bytes, recipient_email):
    """Send the PDF as an email attachment via Gmail SMTP."""
    sender_email = os.environ.get("GMAIL_ADDRESS")
    app_password = os.environ.get("GMAIL_APP_PASSWORD")

    if not sender_email or not app_password:
        raise ValueError("GMAIL_ADDRESS and GMAIL_APP_PASSWORD environment variables must be set.")

    date_str = datetime.now().strftime("%Y-%m-%d")

    msg = MIMEMultipart()
    msg["Subject"] = f"DRAMeXchange Spot Prices — {date_str}"
    msg["From"] = sender_email
    msg["To"] = recipient_email

    body = MIMEText(
        f"Attached: DRAM, Module, and Flash spot prices from DRAMeXchange for {date_str}.",
        "plain",
    )
    msg.attach(body)

    attachment = MIMEBase("application", "pdf")
    attachment.set_payload(pdf_bytes)
    encoders.encode_base64(attachment)
    attachment.add_header(
        "Content-Disposition",
        f"attachment; filename=dramexchange-{date_str}.pdf",
    )
    msg.attach(attachment)

    deliver(sender_email, app_password, recipient_email, msg)


def main():
    recipient_email = "jt@hiddenitecap.com"

    print(f"DRAMeXchange scraper — {datetime.now().strftime('%Y-%m-%d')}")
    screenshot_bytes = capture_screenshot()

    print("Generating PDF...")
    pdf_bytes = convert_to_pdf(screenshot_bytes)

    print("Sending email...")
    send_email(pdf_bytes, recipient_email)


if __name__ == "__main__":
    main()
