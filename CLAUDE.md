# CLAUDE.md: Swanvik Invoice Intake (`invoiceintake-n8n-automation`)

n8n workflows that read emailed supplier invoices, check them and ask a person when something doesn't add up.
Swanvik Builders is a fictional building contractor; all data is synthetic.

## Commands
- Setup: `uv sync` then `cp .env.example .env`
- Run: `docker compose up -d --wait` (n8n on `127.0.0.1:5678`, test inbox on `127.0.0.1:8025`)
- Send invoices: `uv run python scripts/send.py <name>...` (`--list` shows the names)
- Score all 30: `uv run python scripts/evaluate.py --reset` (empties the local inbox, invoices and ledger)
- Tests: `uv run pytest`; with the stack running `uv run pytest -m e2e`
- Model path: `EXTRACTOR=llm LLM_BASE_URL=http://host.docker.internal:9099/v1 docker compose up -d --wait`, then `uv run pytest -m model`
- Lint, format, types: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`
- Save edits made in the n8n editor: `docker compose exec n8n n8n export:workflow --id=invoiceIntake001 --pretty`, then keep the fields the committed file has

## Layout
- `n8n/workflows/`: `invoiceIntake001.json` (intake) and `invoiceReview001.json` (review pages); the file name is the workflow ID
- `n8n/start.sh`: imports credentials on every start, and workflows only when their files changed
- `db/`: loaded once, when the database volume is empty; `docker compose down -v` starts over
- `scripts/invoices.py`: the labelled invoices; order matters, because duplicates and balances depend on earlier ones
- `tests/`, `evals/`, `docs/adr/`, `docs/specs/`, `docs/plans/`

## Conventions
- Whatever reads the invoice only suggests values. Checks live in the "Check the figures" step and in `db/01-schema.sql`, never in a prompt.
- n8n's database login can read invoices and call three functions. Don't grant it table writes.
- Workflows can read environment variables, so secrets are n8n credentials and `start.sh` removes them from the environment.
- Never write `}}` inside an n8n expression: it ends the expression. Build JSON in a code step.
- Text from invoices goes through `esc()` before it reaches a page.
- GET pages change nothing; only the POST applies a decision.

## Don'ts
- No secrets, real companies, people or emails; use `example.com` and `555-01xx` numbers.
- Don't use the words "demo", "demos", "portfolio", "sample project", "freelance" or "freelancing" in committed files (CI checks this, except in this file).
- Never call a live model in tests.

## Definition of Done
- `ruff`, `mypy`, all three test groups and the 30 invoices pass.
- README and ADRs updated when behaviour or a decision changes.
