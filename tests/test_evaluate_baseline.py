"""The eval run fails on a drop against the saved baseline, not on known misses."""

from typing import Any

from evaluate import regressions


def _result(status: int, fields: int, wrong: list[str] | None = None) -> dict[str, Any]:
    return {
        "invoices": 30,
        "right_status_and_reason": status,
        "fields": 189,
        "right_fields": fields,
        "wrong": wrong or [],
    }


def test_known_misses_at_the_baseline_pass() -> None:
    baseline = _result(29, 182, ["x: needs_review"])
    assert regressions(_result(29, 182, ["x: needs_review"]), baseline) == []


def test_better_than_the_baseline_passes() -> None:
    assert regressions(_result(30, 189), _result(29, 182, ["x"])) == []


def test_fewer_right_answers_fail() -> None:
    problems = regressions(_result(28, 182, ["x", "y"]), _result(29, 182, ["x"]))
    assert problems == ["right_status_and_reason fell from 29 to 28"]
    assert regressions(_result(29, 180), _result(29, 182)) == ["right_fields fell from 182 to 180"]


def test_a_wrong_ledger_always_fails() -> None:
    wrong = ["ledger has 13 entries, expected 12"]
    assert regressions(_result(30, 189, wrong), _result(30, 189)) == wrong


def test_a_changed_invoice_set_fails() -> None:
    result = _result(30, 189) | {"invoices": 29}
    assert regressions(result, _result(30, 189)) == ["scored 29 invoices, baseline has 30"]


def test_without_a_baseline_any_wrong_answer_fails() -> None:
    assert regressions(_result(29, 189, ["x: rejected"]), None) == ["x: rejected"]
