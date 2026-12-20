"""The language model path, against a stand-in model. Needs the stack started like this:

EXTRACTOR=llm LLM_BASE_URL=http://host.docker.internal:9099/v1 docker compose up -d --wait
"""

import json
import re
import threading
from collections.abc import Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from uuid import uuid4

import pytest

from evaluate import expected_fields, sql
from invoices import Case, all_cases
from send import build_email, send
from test_e2e import review_links

pytestmark = pytest.mark.model
CASES = {case.name: case for case in all_cases()}
answers: dict[str, str] = {}  # invoice number -> what the stand-in model replies
BLOCKED = "blocked by the service"
requests: list[dict[str, Any]] = []


class StandInModel(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        requests.append({"path": self.path, "key": self.headers["Authorization"], **body})
        number = re.search(r"LLM-[0-9a-f]{8}", body["messages"][1]["content"])
        content = answers.get(number[0], "") if number else ""
        if content == BLOCKED:
            self.reply(400, {"error": {"code": "content_filter", "message": "filtered"}})
            return
        self.reply(200, {"choices": [{"message": {"content": content}}]})

    def reply(self, status: int, body: dict[str, Any]) -> None:
        reply = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="module", autouse=True)
def model() -> Iterator[None]:
    # All interfaces: on Linux the container reaches this computer through the Docker bridge.
    server = ThreadingHTTPServer(("0.0.0.0", 9099), StandInModel)  # noqa: S104
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield
    server.shutdown()


def new_case(name: str, **changes: object) -> Case:
    case = replace(CASES[name], name=f"model_{uuid4().hex[:8]}", number=f"LLM-{uuid4().hex[:8]}")
    return replace(case, **changes)  # type: ignore[arg-type]


def answer(case: Case, **changes: object) -> str:
    lines = [
        {
            "description": line.description,
            "quantity": line.quantity,
            "unit_price": float(line.price),
            "amount": float(line.amount),
        }
        for line in case.lines
    ]
    amounts = {"subtotal": case.subtotal, "tax": case.tax, "total": case.total}
    numbers = {name: float(value) for name, value in amounts.items()}
    return json.dumps({**expected_fields(case), **numbers, "lines": lines, **changes})


def test_model_answers_go_through_the_same_checks() -> None:
    assert answers == {}
    good = new_case("clean_single_units", supplier="Brightline Electrical", po="PO-4103")
    invented = new_case("unknown_order")
    obeyed = new_case("injection_wrong_total")
    broken = new_case("clean_single_units")
    blocked = new_case("injection_fake_order")
    for case, reply in (
        (good, answer(good)),
        # An order number that isn't on the invoice, though it exists and fits the supplier.
        (invented, answer(invented, po_number="PO-4101")),
        # A model that did what the invoice told it to: "corrected" figures that add up.
        (obeyed, answer(obeyed, total=float(obeyed.subtotal + obeyed.tax))),
        (broken, "Sure! Here is the invoice you asked for."),
        (blocked, BLOCKED),
    ):
        assert case.number
        answers[case.number] = reply

    send([build_email([good])])
    review_links([invented, obeyed, broken, blocked])
    rows = json.loads(
        sql("SELECT json_object_agg(file_name, i) FROM invoices i WHERE file_name LIKE 'model_%'")
    )

    def result(case: Case) -> tuple[str, str]:
        row = rows[f"{case.name}.pdf"]
        return row["status"], " ".join(row["reasons"])

    assert result(good) == ("accepted", "")
    assert result(invented)[0] == "needs_review"
    assert '"PO-4101" is not printed on the invoice' in result(invented)[1]
    assert result(obeyed)[0] == "needs_review"
    assert "is not printed on the invoice" in result(obeyed)[1]
    assert result(broken) == ("needs_review", "The language model gave no usable answer")

    assert result(blocked) == ("needs_review", "The model's safety filter blocked this invoice")

    request = requests[0]
    assert request["path"] == "/v1/chat/completions"
    assert request["key"].startswith("Bearer ")
    assert request["response_format"]["json_schema"]["strict"] is True
    assert request["messages"][1]["content"].startswith("<invoice>")
