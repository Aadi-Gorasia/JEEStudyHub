# Cloud Study Hub

The Cloudflare Worker stores the planner, event calendar, packet PDFs, separate
answer PDFs, question references, extraction queue and reports in D1. Its cron
runs every two minutes, retries scheduled planning and reporting jobs, and
processes source pages with Workers AI. The private Vercel desk decrypts a
restricted cloud credential and reads the live planner directly. It can edit
the timetable and set tomorrow's focus without a Mac relay.

## Current limits

The existing packet PDFs and indexed source-page evidence have been migrated.
The complete original source and book archives have not been migrated. D1 Free
has a 500 MB database limit. R2 or another suitable object store is needed for
full archive storage, with its own plan and billing terms. No paid storage was
activated by this project.

Visual transcription uses two model passes and rejects incomplete or unsupported
questions. Agreement is not proof of correctness. Extraction is rate limited
and can take substantial time; unavailable verified questions leave a plan
pending. Separate answer PDFs contain only available answer references.

The hosted Telegram collector is implemented but disabled until a separate
Telegram session is authorized and encrypted GitHub Actions secrets are set.
It needs a new sign-in, not a copy of the live Mac session. The hosted runner
would have account access. The workflow runs every six hours when enabled.
New files are processed temporarily on the runner, with source-page evidence
uploaded to D1. Unrecognized material is recorded for attention.

Cloud work-upload review and automatic marking are not connected yet. The
Vercel desk explicitly indicates this in cloud mode. The existing Mac workflow
must not be treated as a verified cloud replacement for that feature.

## Credentials

Worker secrets are HUB_TOKEN (administration), COLLECTOR_TOKEN (collector
routes only), and DESK_TOKEN (limited desk routes only). Never commit them.
The desk credential is encrypted in the public Vercel vault using the user's
access key. GitHub Actions requires JEEHUB_EDGE_URL, JEEHUB_EDGE_TOKEN,
TELEGRAM_CONFIG and TELEGRAM_SESSION encrypted secrets. Set repository variable
JEEHUB_COLLECTOR_ENABLED to true only after informed authorization and setup.
Do not publish Telegram sessions, API hashes, vault keys, or source files.

## Testing

Run `node --test deploy/edge/worker.test.mjs`. The Python tests use
`.venv/bin/python -m unittest discover -s tests`. Deploy the Worker with
Wrangler against the intended account and database. Schema changes must be
applied before deployment. SQL exports contain private study data and must
remain outside the repository.
