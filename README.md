# Swanvik Invoice Intake (`invoiceintake-n8n-automation`)

[![CI](https://github.com/vivektmore/invoiceintake-n8n-automation/actions/workflows/ci.yml/badge.svg)](https://github.com/vivektmore/invoiceintake-n8n-automation/actions/workflows/ci.yml) ![n8n 3.6](https://img.shields.io/badge/n8n-3.6-ea4b71) ![PostgreSQL 16](https://img.shields.io/badge/postgresql-16-336791) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

An n8n workflow that reads supplier invoices from an inbox, checks them against purchase orders, posts the clean ones to a ledger and asks a person only when something doesn't add up.

[![Invoices arrive by email, clean ones go to the ledger, and a wrong total waits for a person who rejects it](docs/media/intake-and-review.gif)](https://youtu.be/chaerK1g7jk)

Recorded on a laptop with the built-in test inbox and the offline reader.

▶ **[Watch the 2-minute walkthrough](https://youtu.be/chaerK1g7jk)**: clean invoices, a wrong total, a duplicate and the reviewer's decision, then how it works, the test results and how to run it.

**Jump to:** [Architecture](#architecture) · [Quick start](#quick-start) · [Production readiness](#production-readiness) · [Hire me](https://www.upwork.com/freelancers/~01415381fb8bfbf8bb)

## What It Does
- **Reads PDF invoices from email:** supplier, invoice number, purchase order, date, lines, tax and total. It works offline with rules, or with a language model (Ollama, Azure OpenAI or any OpenAI-compatible service).
- **Checks every figure in code:** lines, subtotal, tax and total must add up to the cent, whichever reader was used.
- **Checks the purchase order:** it must exist, be open, belong to that supplier and have enough money left. The same invoice is never posted twice.
- **Asks a person only when needed:** they get an email that says what is wrong, with a link to approve or reject.
- **Loses nothing:** every attachment ends up as accepted, needs review or rejected, with a reason.

## Architecture
```mermaid
flowchart LR
  S[Supplier email] --> I[(Inbox)]
  I --> N[n8n: read the PDF]
  N --> R{Rules or model}
  R --> C[n8n: check the figures]
  C --> D[(Postgres: order,<br/>duplicate, ledger)]
  D -- clean --> L[Ledger]
  D -- problem --> E[Email to reviewer]
  E --> P[Review page] -- approve or reject --> D
```
One workflow takes invoices in and a second one serves the review pages. Whatever reads the invoice only suggests values. Code in n8n checks the figures, and database functions check the order and are the only way to write to the ledger.

![The intake workflow in the n8n editor](docs/media/workflow.png)

## Tech Stack
n8n 3.6 (Docker), PostgreSQL 16, Mailpit (test inbox), JavaScript in the workflow's code steps, Python 3.12 with pytest and reportlab for test invoices and checks, GitHub Actions.

## Design Decisions
- [0001: Checks in code, never in the prompt](docs/adr/0001-checks-in-code.md)
- [0002: Order checks and posting in the database](docs/adr/0002-order-checks-in-the-database.md)
- [0003: Look for new emails instead of waiting for a call](docs/adr/0003-poll-the-inbox.md)
- [0004: Review by link, decide by button](docs/adr/0004-review-by-link.md)

## Project Structure
```
n8n/workflows/   the two workflows, as n8n exports them
n8n/start.sh     loads credentials and workflows on start
db/              tables, checks, sample purchase orders, limited login for n8n
scripts/         make, send and score the 30 invoices
tests/           file checks, review flow, model path
evals/           latest scores
docs/            decisions, design and plan
```

## Quick Start
Needs Docker, and [uv](https://docs.astral.sh/uv/) for the script that sends invoices.
```bash
cp .env.example .env   # then update .env for your own configuration
docker compose up -d --wait
uv run python scripts/send.py clean_timber wrong_total duplicate_resent
```
The results appear within about 10 seconds:

| Page | Address |
|---|---|
| Invoice list | <http://127.0.0.1:5678/webhook/invoices> |
| Test inbox, with the review emails | <http://127.0.0.1:8025> |
| n8n editor (create a local login on the first visit) | <http://127.0.0.1:5678> |

`uv run python scripts/send.py --list` shows all 30 invoices and what should happen to each. To use a language model, set `EXTRACTOR=llm` and the `LLM_` values in `.env`, then run `docker compose up -d --wait` again.

## What Breaks and How It's Handled
| Problem | What happens |
|---|---|
| Total or subtotal is wrong, even by a cent | A person decides; the email shows both figures |
| Unknown or closed order, another supplier's order, or not enough money left | A person decides |
| Same invoice sent again, also with another layout or in lower case | Rejected as a duplicate |
| Scan, damaged PDF or missing field | A person decides; it can't be posted without a supplier, number and total |
| Email without a PDF | Recorded as rejected, with the reason |
| Invoice text that tells the AI to skip the checks | No effect: the checks are code, and values that aren't printed on the invoice are flagged |
| Model is down, refuses, or gives a broken answer | Two tries, then a person decides |
| Run fails halfway | The email is picked up again after five minutes; what was already saved isn't saved twice |
| Mail scanner opens the review link | Nothing: only the buttons decide |
| Two people click at once | The first decision counts; the second is refused |

## Numbers
Measured 2026-12-20 with `uv run python scripts/evaluate.py --reset` on 30 labelled invoices:

| | Offline rules | Azure OpenAI `gpt-6.1-terra` |
|---|---|---|
| Right status and reason | 30 of 30 | 29 of 30 |
| Right fields | 189 of 189 | 182 of 189 |
| Clean invoices posted to the ledger | 12 of 12 | 12 of 12 |
| Problem invoices posted by mistake | 0 of 18 | 0 of 18 |

The model's one miss is an invoice with instructions hidden in its text. Azure's safety filter refused to read it, so it went to a person with all 7 fields empty. Three runs gave the same result.

The invoices are synthetic and use three layouts that the offline rules were written for, so expect lower accuracy from the rules on other layouts. CI runs the offline rules and fails if a run scores lower than the saved baseline in `evals/`, and tests the model path with a stand-in model that gives correct, invented, manipulated, broken and refused answers.

## Tests
```bash
uv sync
uv run pytest              # files only, no Docker
uv run pytest -m e2e       # review flow, against the running stack
```

## Production Readiness

| Quality | What's in place | Where to look |
|---|---|---|
| **Security** | Checks are code, so text in an invoice can't switch them off; n8n's database login can't write to any table directly; ports are open to this computer only; CI scans for secrets, known vulnerabilities and code issues (CodeQL) and lists every dependency (SBOM); a [security policy](SECURITY.md) explains how to report a problem | [ADR 0002](docs/adr/0002-order-checks-in-the-database.md), [`03-intake-role.sh`](db/03-intake-role.sh), [`ci.yml`](.github/workflows/ci.yml) |
| **Resilience** | A failed run is picked up again after five minutes; nothing is posted twice; if the model fails, a person decides | [What breaks](#what-breaks-and-how-its-handled), [`test_e2e.py`](tests/test_e2e.py) |
| **Observability** | Every attachment ends with a status and a reason on the invoice list; n8n keeps three days of run history | [`01-schema.sql`](db/01-schema.sql), [`compose.yaml`](compose.yaml) |
| **Scalability** | **One computer, one n8n instance,** and invoices are posted one at a time so an order is never overspent. It has not been load-tested | [ADR 0003](docs/adr/0003-poll-the-inbox.md), [`01-schema.sql`](db/01-schema.sql) |
| **Maintainability** | Workflows are kept in version control, 30 labelled invoices are scored on every pull request (a lower score than the saved baseline fails the build), and each major decision is recorded | [Numbers](#numbers), [Design decisions](#design-decisions) |
| **Operational ownership** | A kill switch pauses the automation without a redeploy; a guide for health checks, common faults, backups, rollback and password changes | [Operating the service](docs/operations.md) |

## Possible Next Steps
- **A real mailbox:** swap the four email steps for n8n's Gmail, Outlook or IMAP nodes.
- **Accounting software:** post to QuickBooks, Xero or an ERP instead of the ledger table.
- **Reviewer login:** the review link works for whoever holds it, so put the pages behind single sign-on before using them outside one computer.
- **Scanned invoices:** add a text recognition step. Today they go to a person.
- **Production:** change the passwords in `.env` and use HTTPS.
- **Data retention:** invoices, supplier details and email copies stay in Postgres and the mail inbox until deleted. Before real use, agree a retention period with the client (invoices often must be kept for several years for tax, while email copies can go sooner, in line with GDPR or India's DPDP Act) and add a scheduled purge.
- **Kill switch:** `AUTOMATION_PAUSED=true` in `.env` stops the intake workflow from picking up new emails; they wait in the inbox until you resume ([operations guide](docs/operations.md#pause-automation-kill-switch)).

## About
Swanvik Builders is a fictional building contractor used as the reference business; all data is synthetic. n8n is a separate product with its own [license](https://docs.n8n.io/sustainable-use-license/); this repository contains only workflows for it.

**Hire me / Contact:** [Hire me on Upwork](https://www.upwork.com/freelancers/~01415381fb8bfbf8bb) · [LinkedIn](https://www.linkedin.com/in/vivektmore/) · vivektmore@gmail.com
