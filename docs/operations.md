# Operating the service

What the person running it checks and does. It runs on one computer with Docker Compose; there is
no cloud deployment. Setting it up is in the [README](../README.md#quick-start).

## Who does what

The owner keeps `.env`, updates and backups. The reviewer in `REVIEWER_EMAIL` decides the invoices
that don't add up.

## Health

```sh
docker compose ps
```

All three services should say `healthy`. The n8n check loads the invoice list, so it passes only
when the workflows are running and the database answers.

## What to look at

- **The invoice list** (<http://127.0.0.1:5678/webhook/invoices>): every attachment with its status
  and reason.
- **Executions** in the n8n editor: each run, step by step. Three days are kept.
- **Logs:** `docker compose logs --tail 100 n8n`

Nothing sends an alert when a run fails, so look at the failed executions regularly, or add an
error workflow in n8n.

## When something is wrong

| Sign | Likely cause | What to do |
|---|---|---|
| n8n isn't `healthy` | It is still starting, or the database is down | Wait three minutes, then read the logs |
| An email isn't on the list | Its run failed | It is tried again after five minutes; look at the failed execution |
| Every invoice needs review | The model is down or its settings are wrong | Check the `LLM_` values in `.env`, or set `EXTRACTOR=rules` |
| The reviewer gets no email | The mail server is down or the address is wrong | Open the test inbox at <http://127.0.0.1:8025>; check `REVIEWER_EMAIL` |

## Backing up

Nothing is backed up automatically. This saves the invoices, orders and ledger to a file:

```sh
docker compose exec -T db pg_dump -U invoices_owner invoices > invoices.sql
```

The file holds supplier data and review links, so keep it private and out of the repository.

## Pause automation (kill switch)

Set `AUTOMATION_PAUSED=true` to stop automated actions within about a minute, without changing a workflow.

- **What stops:** the intake workflow stops before it looks at the inbox, so no email is claimed, read, sent to a model, posted to the ledger or forwarded to the reviewer. New emails wait in the inbox and are picked up, oldest first, once you resume.
- **What keeps working:** review links for invoices already waiting, the database and the mail inbox.

Set `AUTOMATION_PAUSED=true` in `.env` and run `docker compose up -d` (a plain restart keeps the old value); set it back to `false` and run the same command to resume.

## Rolling back

Back up first. Then check out the last good version and start it:

```sh
git checkout <tag>
docker compose up -d --wait
```

Workflow files that differ are loaded again, which replaces edits made in the n8n editor. The
database keeps its data and its current tables and functions: the files in `db/` run only when the
database is first created. If the n8n version in `compose.yaml` changed too, don't assume the older
one starts: n8n upgrades its own data and may not read it afterwards.

## Changing passwords and keys

| Key | How |
|---|---|
| `LLM_API_KEY` | Change it in `.env`, then `docker compose up -d --wait`. |
| Database passwords | `.env` sets them only when the database is first created. Later, change the password in Postgres with `ALTER ROLE` first, then in `.env`, then `docker compose up -d --wait`. |

## Limits to know

- **Review links work for whoever holds them.** Put the pages behind a login before opening them
  beyond this computer.
- **One n8n instance,** and how many invoices it takes at once has not been tested.
- **Invoices and emails are kept until someone deletes them.** Decide how long to keep them.
