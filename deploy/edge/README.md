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
The review workflow uses the same restricted edge credential. It needs a new sign-in, not a copy of the live Mac session. The hosted runner
would have account access. The workflow runs every six hours when enabled.
New files are processed temporarily on the runner, with source-page evidence
uploaded to D1. Unrecognized material is recorded for attention.

Cloud work uploads accept PDFs up to 25 MB and retain them in D1 with a
150 MB application storage limit. The hosted review workflow checks file
integrity, compares question regions with the original, and uses cloud vision
to read changed work. It runs every two hours when the hosted workflows are
enabled. Unmapped answer keys and ambiguous marks remain uncertain. The review
has been tested with synthetic PDFs, and requires a successful hosted run
before it is considered operational. Reports can be generated in the desk.

Original archives require object storage such as R2 for practical full-file
retention. R2 subscription activation and possible usage charges require
separate approval. No original archive deletion is performed.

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

## Private archive migration

The archive inventory covers the study library, Telegram imports, packet
outputs, submissions and reports. A sanitized SQLite snapshot excludes runtime
settings, job records and agent-run logs. Credentials and model files are not
included. The current inventory is approximately 11.79 GiB after deduplication.

R2 must be activated by the account owner and a private Standard bucket named
`jee-study-hub-archive` must exist. R2 has usage-based charges above its free
allowance. Once activated, deploy with
`wrangler deploy --config deploy/edge/wrangler.archive.toml`, then run
`.venv/bin/python scripts/migrate_cloud_archive.py --upload --max-gib 14`.
The uploader checks each part against its SHA-256 and verifies the remote
manifest. It resumes from existing verified parts and never deletes local files.
The hosted collector archives newly received Telegram attachments after the
binding is available. Keep the archive configuration for future deployments
so the binding is retained.

Never commit the private inventory, SQLite snapshot or credentials.
