# Design: Swanvik Invoice Intake
Date: 2026-12-20 · Status: Accepted

## Goal
Accounts payable at Swanvik Builders gets supplier invoices by email. Post the clean ones without anyone typing, and show a person only those that need a decision, with the reason.

Not included: real mailboxes, accounting software, text recognition for scans, cloud hosting.

## Approaches
1. **Everything in n8n, with checks in code steps and the database (chosen).** Easy to see and change, and runs with one command.
2. **n8n for email, a Python service for reading and checking.** Easier to unit test, but a second service to run.
3. **A Python service only.** Gives up what n8n is good at: a flow that people can see and edit.

## Flow
1. Every 10 seconds, find new emails and claim them.
2. Take the text from each PDF, then read the fields with rules or a model.
3. Check the figures. Save the invoice with the purchase order and duplicate checks, and post it when it is clean.
4. Otherwise email the reviewer a link. They approve or reject on a page, once.

## Result for every attachment
| Status | When |
|---|---|
| accepted | No problems, or approved by a person |
| needs_review | Anything missing, unreadable or that doesn't add up |
| rejected | Duplicate of a posted invoice, no PDF, or rejected by a person |

## Success
All 30 labelled invoices get the right status and reason, only clean ones reach the ledger, and each decision counts once.
