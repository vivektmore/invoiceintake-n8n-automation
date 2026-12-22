"""Send all labelled invoices through the running workflow and score the results.

uv run python scripts/evaluate.py --reset

--reset is required: it empties the local inbox, the invoices and the ledger first, because
duplicates and order balances depend on what was posted before.

The run is compared with the last accepted score for the same reader (evals/<reader>.json):
it fails when fewer invoices or fields are right than before, or when the ledger is wrong.
Only a run that holds or beats the baseline replaces it; --accept saves a lower score on purpose.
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


SCORED = ("right_status_and_reason", "right_fields")


def regressions(result: dict[str, Any], baseline: dict[str, Any] | None) -> list[str]:
    """Why this run is worse than the baseline; with no baseline, any wrong answer counts."""
    problems = [w for w in result["wrong"] if w.startswith("ledger has")]
    if baseline is None:
        return list(result["wrong"])
    if result["invoices"] != baseline["invoices"]:
        problems.append(
            f"scored {result['invoices']} invoices, baseline has {baseline['invoices']}"
        )
    for key in SCORED:
        if result[key] < baseline[key]:
            problems.append(f"{key} fell from {baseline[key]} to {result[key]}")
    return problems


def load_baseline(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description="Score the workflow on the labelled invoices.")
    parser.add_argument(
        "--reset", action="store_true", required=True, help="empty the local inbox and database"
    )
    parser.add_argument(
        "--accept", action="store_true", help="save this score as the baseline even if lower"
    )
    args = parser.parse_args()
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
    path = ROOT / "evals" / f"{result['reader'] or 'unknown'}.json"
    problems = regressions(result, load_baseline(path))
    print(json.dumps(result, indent=2))
    if problems and not args.accept:
        print("Worse than the baseline in " + path.name + ":")
        for problem in problems:
            print(f"  {problem}")
        return 1
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
