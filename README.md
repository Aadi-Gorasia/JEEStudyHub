# JEE Study Hub

A local study workspace for macOS. It collects Telegram documents, indexes question sources, plans daily packets around dated tests and homework, and serves a private dashboard over Tailscale.

## Daily operation

- Telegram is checked every 15 minutes. Downloads and message checkpoints are saved locally.
- The indexer catalogs the Modules folder and the Physics, Chemistry and Math subject libraries. Chapter-specific assignments, DPPs and modules are indexed in batches. Other files remain searchable under materials and can be classified in the dashboard. Scanned pages are read with local Tesseract. Source files stay in place.
- The planner checks every five minutes. It prepares tomorrow's packet after 20:00 IST and can refresh an unsubmitted packet before 02:00 when source notices change. Every standard packet requires at least 20 unused questions per subject. A subject-only focus can be set in the dashboard.
- Test notices in the next seven days and recent homework inform chapter selection. A close test takes priority. Explicit exercise references are used when the source heading can be identified. Ambiguous references remain chapter-level practice.
- Each packet has a cover, four question cards per page, working space and a local source manifest. Source pages are checked with OCR before publication. Previously issued source IDs, fingerprints and similar question text are checked to reduce repeats across copies. The planner prefers matching DPPs when available. The planner refuses to publish when it cannot find enough qualifying questions. Practice coverage warnings remain visible.
- Taildrop checks the configured personal iPad every five minutes and sends newly published packets. The dashboard also serves PDFs directly. Received Taildrop PDFs with a recognizable date are routed to Working when their pages match the packet. Other files go to Needs Review.
- At 23:00 IST the reviewer generates a daily PDF report. Sunday also produces a weekly report. A missed daily report is recovered the next day when possible.
- Annotated PDFs uploaded through the dashboard go to Working when some question areas have edits. When all areas have edits they go to Done. You can also mark a submission complete explicitly. Visible edits are counted without assuming correctness. Self-marked results drive spaced revision intervals of 1, 3, 7 or 14 days.
- The dashboard shows homework, backlog, timetable entries and estimated study blocks. It can trigger checks, indexing, planning and reports. Its question interface uses Ollama on localhost. Schedule focus can be saved and tomorrow's unsubmitted packet rebuilt with the prior version retained.

## Local files

The default data directory is `~/Study/JEE Prep/StudyHub`. Daily PDFs and manifests are in `Daily/YYYY-MM-DD`. Submissions go to `Working` or `Done`. Reports, logs, the SQLite database and superseded packets are stored separately. Modules are read from `~/Study/JEE Prep/Modules`. Telegram credentials and the session are stored privately under `~/Library/Application Support/JEEStudyHub` and must never be committed.

## Setup on a Mac

Install Python 3.11 or newer, Tesseract, Tailscale and Ollama. Sign in to Tailscale and make sure the desired Ollama model is installed. The default model is `qwen2.5:3b`. Set `JEEHUB_MODEL` for a manually started dashboard to use a different model.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m jeehub init
.venv/bin/python -m jeehub index
.venv/bin/python scripts/install.py --host YOUR_TAILSCALE_IP --peer YOUR_IPAD_HOSTNAME
```

Initialization imports the existing local JEE Telegram archive, timetable evidence and historical packet references. It copies the existing authorized Telegram session when available. On a fresh machine without that archive, adapt the private configuration and authenticate Telegram before starting the collector. Set the `taildrop_peer` setting in the local database to the intended personal iPad's Tailscale hostname. Never expose the dashboard to the public internet.

Open `http://YOUR_TAILSCALE_IP:8765` on a device connected to the same Tailscale network. The Mac must be awake, signed in and reachable. The installed awake job prevents system sleep on AC power. macOS power scheduling is managed separately.

## Operations

```sh
.venv/bin/python -m jeehub status
.venv/bin/python -m jeehub collect
.venv/bin/python -m jeehub index
.venv/bin/python -m jeehub plan
.venv/bin/python -m jeehub review --manual
.venv/bin/python -m jeehub transfer
.venv/bin/python scripts/install.py --remove
```

The installer uses per-user launchd jobs, including a 23:00 review trigger. Removing jobs preserves study data. Logs are in the local data directory. A running dashboard does not prove that a packet has been published. Check the packet date and workflow status.

## Limits and recovery

OCR can misread mathematical symbols, diagrams or headings. Question crops and chapter matching are best-effort and can require inspection. An official answer key is not synthesized. The separate answer PDF includes original printed key pages when the source exercise and question number can be located. Other entries remain explicitly unverified. Source references are retained in the manifest and answer-key PDFs are excluded from student packets. A missing or ambiguous DPP is reported as a warning. Imported timetable and test dates depend on explicit evidence. A notice without a precise syllabus cannot support chapter-specific planning.

A PDF edit is evidence of work, not proof of correctness. Reports and spaced revision use self-marked results when available. Taildrop delivery depends on the device being online and Tailscale accepting transfers. A received packet may still need to be opened on the iPad. The dashboard provides a second delivery route.

The dashboard is intended for a trusted private Tailscale network. It has same-origin checks for changes and no public authentication layer. Do not port-forward it. The repository contains code only and excludes credentials, databases and student documents.

If a packet is blocked, inspect the planner status and index errors in the dashboard and local logs. The previous published version is preserved when rebuilding. The system retries scheduled jobs after transient failures. Source files and submissions are never deleted by the scheduler.
