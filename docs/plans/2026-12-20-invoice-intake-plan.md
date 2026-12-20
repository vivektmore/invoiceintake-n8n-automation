# Plan: Swanvik Invoice Intake
Date: 2026-12-20 · Design: [invoice intake](../specs/2026-12-20-invoice-intake-design.md)

1. **Stack:** Compose file with n8n, Postgres and the test inbox; credentials and workflows load on first start.
2. **Database:** tables, the functions for claiming, recording and deciding, and a limited login.
3. **Invoices:** 30 labelled cases in three layouts, made as PDFs.
4. **Intake workflow:** receive, read, check, ask a person.
5. **Review workflow:** page, decision, original PDF, invoice list.
6. **Checks:** score the 30 invoices, test the review flow, test the model path with a stand-in model.
7. **CI and docs:** quick start on a clean machine, README, decisions.
