"""The running stack: what a reviewer can and can't do. Needs `docker compose up -d --wait`."""

import os
import re
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest

from evaluate import MAIL, sql
from invoices import Case, all_cases
from send import build_email, send

pytestmark = pytest.mark.e2e
N8N = f"http://127.0.0.1:{os.environ.get('N8N_PORT', '5678')}/webhook/"
CASES = {case.name: case for case in all_cases()}


@pytest.fixture(scope="module")
def web() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=N8N, timeout=20) as client:
        yield client


def new_case(name: str, **changes: object) -> Case:
    """A labelled case under a new name and number, so runs don't see each other's invoices."""
    serial = uuid4().hex[:8]
    case = replace(CASES[name], name=f"e2e_{serial}", number=f"E2E-{serial}")
    return replace(case, **changes)  # type: ignore[arg-type]


def review_links(cases: list[Case]) -> list[str]:
    """Email the invoices and return the review token from each email to the reviewer."""
    send([build_email([case]) for case in cases])
    tokens: dict[str, str] = {}
    deadline = time.monotonic() + 60
    while len(tokens) < len(cases) and time.monotonic() < deadline:
        time.sleep(2)
        for case in cases:
            found = httpx.get(
                f"{MAIL}/api/v1/search",
                params={"query": f'to:ap.reviewer@swanvik-builders.example.com "{case.name}.pdf"'},
                timeout=15,
            ).json()["messages"]
            if found:
                text = httpx.get(f"{MAIL}/api/v1/message/{found[0]['ID']}", timeout=15).json()[
                    "Text"
                ]
                match = re.search(r"token=([0-9a-f-]{36})", text)
                assert match, text
                tokens[case.name] = match[1]
    return [tokens[case.name] for case in cases]


def ledger_entries(case: Case) -> int:
    return int(sql(f"SELECT count(*) FROM ledger WHERE invoice_number = '{case.number}'"))  # noqa: S608


def decide(web: httpx.Client, token: str, decision: str) -> httpx.Response:
    return web.post("review", data={"token": token, "decision": decision})


def test_reviewer_decisions(web: httpx.Client) -> None:
    approve, reject, scan = (
        new_case("wrong_total", total_error=Decimal("0.50")),
        new_case("unknown_order"),
        new_case("scan"),
    )
    approve_token, reject_token, scan_token = review_links([approve, reject, scan])

    # Opening the link shows the reason and the PDF, and decides nothing.
    page = web.get("review", params={"token": approve_token})
    assert page.status_code == 200
    assert "but the total is" in page.text
    assert "Approve and post" in page.text
    pdf = web.get("review/file", params={"token": approve_token})
    assert pdf.content.startswith(b"%PDF")
    assert ledger_entries(approve) == 0

    # Two clicks at the same moment: one is applied, the other is told it was already decided.
    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(lambda _: decide(web, approve_token, "approve"), range(2)))
    assert sorted(answer.status_code for answer in answers) == [200, 409]
    assert ledger_entries(approve) == 1

    assert decide(web, reject_token, "reject").status_code == 200
    late = decide(web, reject_token, "approve")
    assert late.status_code == 409
    assert "already decided" in late.text
    assert ledger_entries(reject) == 0

    # Nothing could be read, so there is nothing to post.
    refused = decide(web, scan_token, "approve")
    assert refused.status_code == 409
    assert "Reject it and ask for a new copy" in refused.text


@pytest.mark.parametrize("token", ["", "not-a-token", "' OR 1=1 --", str(uuid4())])
def test_unknown_review_links_are_refused(web: httpx.Client, token: str) -> None:
    assert web.get("review", params={"token": token}).status_code == 404
    assert decide(web, token, "approve").status_code == 409


def test_text_from_an_invoice_is_never_shown_as_html(web: httpx.Client) -> None:
    case = new_case("wrong_total", supplier="<img src=x onerror=alert(1)> Ltd")
    # The sender's address is made from the supplier, so give this one a plain address.
    email = build_email([case])
    email.replace_header("From", "billing@odd-supplier.example.com")
    email.replace_header("Message-ID", f"<{case.name}@odd-supplier.example.com>")
    send([email])
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        time.sleep(2)
        token = sql(
            f"SELECT review_token FROM invoices WHERE file_name = '{case.name}.pdf'"  # noqa: S608
        )
        if token:
            break
    for page in (web.get("review", params={"token": token}), web.get("invoices")):
        assert "onerror" in page.text
        assert "<img" not in page.text


def test_workflow_role_cannot_write_to_the_ledger_or_invoices() -> None:
    allowed = sql(
        "SELECT string_agg(table_name || ' ' || privilege_type, ', ')"
        " FROM information_schema.role_table_grants WHERE grantee = 'intake'"
    )
    assert allowed == "invoices SELECT"
