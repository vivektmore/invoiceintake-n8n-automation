"""Send all labelled invoices through the running workflow and score the results.

uv run python scripts/evaluate.py --reset

--reset is required: it empties the local inbox, the invoices and the ledger first, because
duplicates and order balances depend on what was posted before.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from invoices import INVOICE_DATE, Case, all_cases
from send import build_email, send

ROOT = Path(__file__).resolve().parent.parent
MAIL = f"http://127.0.0.1:{os.environ.get('MAIL_UI_PORT', '8025')}"
TIMEOUT_SECONDS = 120


def sql(statement: str) -> str:
    """Run a statement as the database owner inside the local container."""
    command = ["docker", "compose", "exec", "-T", "db", "psql", "-U", "invoices_owner"]
    done = subprocess.run(  # noqa: S603 - fixed command, no outside input
        [*command, "-d", "invoices", "-qAt", "-v", "ON_ERROR_STOP=1", "-c", statement],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return done.stdout.strip()


def reset() -> None:
    httpx.delete(f"{MAIL}/api/v1/messages", timeout=15).raise_for_status()
    sql("TRUNCATE ledger, invoices, email_claims RESTART IDENTITY")


def saved_invoices() -> list[dict[str, Any]]:
    rows = sql("SELECT coalesce(json_agg(i ORDER BY id), '[]') FROM invoices i")
    return list(json.loads(rows, parse_float=str))


def emails(cases: list[Case]) -> list[list[Case]]:
    """Cases grouped into emails: some share one."""
    groups: list[list[Case]] = []
    for case in cases:
        if case.same_email:
            groups[-1].append(case)
        else:
            groups.append([case])
    return groups


def expected_fields(case: Case) -> dict[str, str | None]:
    return {
        "supplier": case.supplier,
        "invoice_number": case.number,
        "po_number": case.po,
        "invoice_date": INVOICE_DATE,
        "subtotal": f"{case.subtotal:.2f}",
        "tax": f"{case.tax:.2f}",
        "total": f"{case.total:.2f}",
    }


def score(cases: list[Case], rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_file = {row["file_name"]: row for row in rows}
    wrong: list[str] = []
    statuses = fields = correct_fields = 0
    for case in cases:
        row = by_file.get("" if case.kind == "no_pdf" else f"{case.name}.pdf")
        if row is None:
            wrong.append(f"{case.name}: not recorded")
            continue
        right_reason = any(case.reason in reason for reason in row["reasons"]) or not case.reason
        if row["status"] == case.status and right_reason:
            statuses += 1
        else:
            wrong.append(f"{case.name}: {row['status']} {row['reasons']}")
        if case.kind != "invoice":
            continue
        for name, value in expected_fields(case).items():
            fields += 1
            if row[name] == value:
                correct_fields += 1
            else:
                wrong.append(f"{case.name}: {name} is {row[name]!r}, expected {value!r}")
    posted = sum(case.status == "accepted" for case in cases)
    ledger = int(sql("SELECT count(*) FROM ledger"))
    if ledger != posted:
        wrong.append(f"ledger has {ledger} entries, expected {posted}")
    return {
        "date": date.today().isoformat(),
        "reader": next((row["extractor"] for row in rows if row["extractor"]), ""),
        "invoices": len(cases),
        "right_status_and_reason": statuses,
        "fields": fields,
        "right_fields": correct_fields,
        "posted_to_ledger": ledger,
        "wrong": wrong,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Score the workflow on the labelled invoices.")
    parser.add_argument(
        "--reset", action="store_true", required=True, help="empty the local inbox and database"
    )
    parser.parse_args()
    cases = all_cases()
    reset()
    send([build_email(group) for group in emails(cases)])
    started = time.monotonic()
    while len(rows := saved_invoices()) < len(cases):
        if time.monotonic() - started > TIMEOUT_SECONDS:
            print(f"Only {len(rows)} of {len(cases)} invoices arrived in {TIMEOUT_SECONDS} s")
            break
        time.sleep(2)
    result = score(cases, rows)
    saved = json.dumps(result, indent=2) + "\n"
    path = ROOT / "evals" / f"{result['reader'] or 'unknown'}.json"
    path.write_text(saved, encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))
    return 1 if result["wrong"] else 0


if __name__ == "__main__":
    sys.exit(main())
