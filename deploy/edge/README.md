# Cloud Study Hub

The Cloudflare Worker stores the planner, event calendar, packet PDFs, separate
answer PDFs, question references, extraction queue and reports in D1. Its cron
runs every two minutes, retries scheduled planning and reporting jobs, and
processes source pages with Workers AI. The private Vercel desk decrypts a
restricted cloud credential and reads the live planner directly. It can edit
the timetable and set tomorrow's focus without a Mac relay.

## Current limits

The existing packet PDFs and a bounded set of indexed source-page evidence
have been migrated. The complete original library is not queryable by the
planner. Free D1 storage is limited to 500 MB per database and 5 GB per
account, with daily read and write limits. See the private archive instructions
below for a separate encrypted backup. No paid storage is required or enabled.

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

To run a seven-day cloud workflow simulation without contacting live services,
run `.venv/bin/python scripts/simulate_cloud_week.py`. Node must support
`node:sqlite`. The simulation uses the production Worker, PDF writer and
hosted review code with a local SQLite adapter, synthetic questions and a
deterministic AI stand-in. It writes PDFs, marked submissions, a database and
Results.json under `~/Documents/ChatGPT/jee/simulations`. It also checks
single-subject focus, exhausted sources and review resumption after the
daily request guard. Review invocations and clock changes are accelerated.
This does not verify live Telegram, model accuracy, Cloudflare quotas or
deployment availability.

## Free private archive backup

The archive inventory covers the study library, Telegram imports, packet
outputs, submissions and reports. The sanitized SQLite snapshot excludes
runtime settings, job records and agent-run logs. Credentials and model
files are excluded. The deduplicated inventory is approximately 11.79 GiB.

The archive can be packed into authenticated, encrypted 48 MiB parts using
the Study Hub access key. Keep that key safe separately. Losing it makes
the archive unrecoverable. Upload the entire parts folder, including
`index.json`, to private storage with sufficient free space. Check the
storage quota first. A Drive backup is cold storage and is not directly
readable by the live planner. The local source files are never deleted.

```sh
.venv/bin/python scripts/pack_private_archive.py verify /path/to/parts
.venv/bin/python scripts/pack_private_archive.py restore /path/to/parts --output /path/to/new-folder
```

Verification prompts for the access key, reads every part and checks all
object hashes without writing a restored copy. Restoration creates a new
folder with a manifest and content-addressed objects. The manifest maps
original names to object hashes. Never commit the private inventory,
snapshot, parts or credentials.

The optional R2 integration is disabled unless separately configured.
Do not activate it for a zero-cost deployment. Cloudflare free quotas can
stop jobs when exhausted, and Cloud AI output remains unverified until
checked against its source. The cloud planner does not automatically
import encrypted Drive backups.
