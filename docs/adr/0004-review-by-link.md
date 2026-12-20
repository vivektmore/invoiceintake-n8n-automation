# 0004. Review by link, decide by button
- Status: Accepted
- Date: 2026-12-20

## Context
A reviewer should decide from an email without an n8n login. Mail scanners and previews open links by themselves.

## Decision
The email has one link with a random token. Opening it shows the invoice, the reasons and the original PDF. Only the Approve and Reject buttons send a decision, and the database accepts one per invoice.

## Alternatives considered
- Approve and reject links in the email: a mail scanner could approve an invoice.
- n8n's own "send and wait" step: it keeps a run open for every waiting invoice and can't check again before posting.

## Consequences
Whoever has the link can decide, and the decision is saved under the reviewer address from the settings. That is fine on one computer; add a login before using it more widely.
