"""The labelled invoices and the workflow files, without the running stack."""

import json
from pathlib import Path

import pytest

from invoices import all_cases, make_pdf

WORKFLOWS = sorted(
    (Path(__file__).resolve().parent.parent / "n8n" / "workflows").glob("*.json"),
)


def test_case_names_are_unique_and_every_result_is_covered() -> None:
    cases = all_cases()
    assert len(cases) == len({case.name for case in cases}) == 30
    assert {case.status for case in cases} == {"accepted", "needs_review", "rejected"}
    assert all(case.reason for case in cases if case.status != "accepted")


def test_pdfs_are_the_same_on_every_run() -> None:
    for case in all_cases():
        assert make_pdf(case) == make_pdf(case)
        assert make_pdf(case).startswith(b"%PDF")


def test_totals_are_wrong_only_where_the_case_says_so() -> None:
    for case in all_cases():
        adds_up = case.total == case.subtotal + case.tax
        assert adds_up == (case.total_error == 0), case.name


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.stem)
def test_workflow_file_is_ready_to_import(path: Path) -> None:
    workflow = json.loads(path.read_text(encoding="utf-8"))
    nodes = {node["name"]: node for node in workflow["nodes"]}
    assert workflow["id"] == path.stem
    assert len(nodes) == len(workflow["nodes"])

    # Every arrow joins nodes that exist.
    for source, outputs in workflow["connections"].items():
        targets = [link["node"] for branch in outputs["main"] for link in branch]
        assert {source, *targets} <= nodes.keys()

    # Credentials are named, never included, and test data pinned in the editor stays out.
    for node in nodes.values():
        for credential in node.get("credentials", {}).values():
            assert credential.keys() == {"id", "name"}
    assert not workflow.get("pinData")


def test_start_script_imports_every_credential_and_workflow_used() -> None:
    script = (WORKFLOWS[0].parent.parent / "start.sh").read_text(encoding="utf-8")
    assert len(WORKFLOWS) == 2
    for path in WORKFLOWS:
        assert f"publish:workflow --id={path.stem}" in script
        for node in json.loads(path.read_text(encoding="utf-8"))["nodes"]:
            for credential in node.get("credentials", {}).values():
                assert credential["id"] in script


def test_expressions_do_not_end_early() -> None:
    # n8n ends an expression at the first "}}", so one inside it breaks the node silently.
    for path in WORKFLOWS:
        for node in json.loads(path.read_text(encoding="utf-8"))["nodes"]:
            for value in node["parameters"].values():
                if isinstance(value, str) and value.startswith("={{"):
                    assert value.count("}}") == value.count("{{"), node["name"]
