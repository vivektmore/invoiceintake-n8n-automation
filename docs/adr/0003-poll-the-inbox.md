# 0003. Look for new emails instead of waiting for a call
- Status: Accepted
- Date: 2026-12-20

## Context
The test inbox can call n8n when an email arrives, but it calls once. If n8n is restarting at that moment, the invoice is lost.

## Decision
The workflow looks for emails without a "done" tag every 10 seconds. It claims each one in the database for five minutes and tags it only after everything in it is saved.

## Alternatives considered
- Call on arrival: faster by a few seconds, but loses invoices.
- Use read and unread: opening an email by hand would hide it from the workflow.

## Consequences
A failed run repeats by itself, and saving twice is harmless (decision 0002). In rare cases the reviewer gets the same email twice. A real mailbox would keep this pattern with a folder or label.
