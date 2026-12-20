# 0002. Order checks and posting in the database
- Status: Accepted
- Date: 2026-12-20

## Context
Duplicate and balance checks depend on what is already posted. If the workflow reads the balance in one step and posts in another, two invoices can both use the last of an order's money.

## Decision
Two Postgres functions do it in one transaction: `record_invoice` saves the result and posts a clean invoice, and `decide_invoice` applies one decision. n8n's login can call them and read invoices, but can't write to any table.

## Alternatives considered
- Separate n8n database steps: easier to see on the canvas, but not safe when two runs overlap.
- A small API in front of the database: one more service to run, for the same guarantee.

## Consequences
A mistake in the workflow can't post an invoice twice or change the ledger. Part of the logic is SQL, so it isn't visible in the n8n editor.
