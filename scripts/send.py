"""Email one or more of the labelled invoices to the local inbox.

uv run python scripts/send.py clean_timber wrong_total
uv run python scripts/send.py --list
"""

import argparse
import os
import smtplib
from collections.abc import Sequence
from email.message import EmailMessage

from invoices import INBOX, Case, all_cases, make_pdf


def build_email(cases: Sequence[Case]) -> EmailMessage:
    """One email with a PDF per case."""
    email = EmailMessage()
    email["From"] = cases[0].sender
    email["To"] = INBOX
    email["Subject"] = f"Invoice from {cases[0].supplier}"
    # The scoring script finds each case's result by this header.
    email["Message-ID"] = f"<{cases[0].name}@{cases[0].sender.partition('@')[2]}>"
    email.set_content("Please find our invoice attached.")
    for case in cases:
        if case.kind != "no_pdf":
            email.add_attachment(
                make_pdf(case), maintype="application", subtype="pdf", filename=f"{case.name}.pdf"
            )
    return email


def send(emails: Sequence[EmailMessage]) -> None:
    port = int(os.environ.get("MAIL_SMTP_PORT", "1025"))
    with smtplib.SMTP("127.0.0.1", port, timeout=15) as smtp:
        for email in emails:
            smtp.send_message(email)


def main() -> None:
    cases = {case.name: case for case in all_cases()}
    parser = argparse.ArgumentParser(description="Email labelled invoices to the local inbox.")
    parser.add_argument("names", nargs="*", metavar="name", help="which invoices to send, in order")
    parser.add_argument("--list", action="store_true", help="show the names and expected results")
    args = parser.parse_args()
    if unknown := [name for name in args.names if name not in cases]:
        parser.error(f"unknown invoice: {', '.join(unknown)} (try --list)")
    if args.list or not args.names:
        for case in cases.values():
            print(f"{case.name:28}{case.status:14}{case.reason}")
        return
    send([build_email([cases[name]]) for name in args.names])
    print(f"Sent {len(args.names)}. Results: http://127.0.0.1:5678/webhook/invoices")


if __name__ == "__main__":
    main()
