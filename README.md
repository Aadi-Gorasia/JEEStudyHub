# JEE Study Hub

> **Successor to JEEPrepAgent.** I moved to Study Hub to bring the earlier packet generator and the expanding indexing, verification, review and planning workflows into one maintainable workspace. The [archived JEEPrepAgent](https://github.com/Aadi-Gorasia/JEEPrepAgent) preserves the earlier implementation.

A local study workspace for macOS. It collects Telegram documents, indexes question sources, plans daily packets around dated tests and homework, and serves a private dashboard over Tailscale.

## Daily operation

- Telegram is checked every 15 minutes. Downloads and message checkpoints are saved locally.
- The indexer catalogs the Modules folder and the Physics, Chemistry and Math subject libraries. Chapter-specific assignments, DPPs and modules are indexed in batches. Other files remain searchable under materials and can be classified in the dashboard. Scanned pages are read with local Tesseract. Source files stay in place.
- The planner checks every five minutes. It prepares tomorrow's packet after 20:00 IST and can refresh an unsubmitted packet before 02:00 when source notices change. Every standard packet requires at least 20 unused questions per subject. A subject-only focus can be set in the dashboard.
- Large reference books are supplementary. The planner checks chapter modules and DPPs first, including unfinished issued work and unindexed primary volumes. Book questions are eligible only after that check passes. Unmapped primary pages keep the gate closed. Volume scanning runs incrementally and its progress appears in the dashboard.
- Test notices in the next seven days and recent homework inform chapter selection. A close test takes priority. Explicit exercise references are used when the source heading can be identified. Ambiguous references remain chapter-level practice.
- Each packet has a cover, a full-page dotted grid, and variable-size question cards with working space and estimated times. Printed exercise and PYQ labels appear when verified; otherwise the section is marked unverified. A separate source index links each question to the original file and page, with crop coordinates and hashes in CSV and JSON. Source pages are checked with OCR before publication. Previously issued source IDs, fingerprints and similar question text are checked to reduce repeats across copies. The planner prefers matching DPPs when available. The planner refuses to publish when it cannot find enough qualifying questions. Practice coverage warnings remain visible.
- Taildrop checks the configured personal iPad every five minutes and sends newly published packets. The dashboard also serves PDFs directly. Received Taildrop PDFs with a recognizable date are routed to Working when their pages match the packet. Other files go to Needs Review.
- At 23:00 IST the reviewer generates a daily PDF report. Sunday also produces a weekly report. A missed daily report is recovered the next day when possible.
- Annotated PDFs uploaded through the dashboard go to Working when some question areas have edits. When all areas have edits they go to Done. You can also mark a submission complete explicitly. Visible edits are counted without assuming correctness. Self-marked results drive spaced revision intervals of 1, 3, 7 or 14 days.
- The dashboard shows homework, backlog, timetable entries and estimated study blocks. It can trigger checks, indexing, planning and reports. Its question interface uses Ollama on localhost. Schedule focus can be saved and tomorrow's unsubmitted packet rebuilt with the prior version retained.

## Local files

The default data directory is `~/Study/JEE Prep/StudyHub`. Daily PDFs and manifests are in `Daily/YYYY-MM-DD`. Submissions go to `Working` or `Done`. Reports, logs, the SQLite database and superseded packets are stored separately. Per-day source indexes live in `Sources/YYYY-MM-DD`. Modules are read from `~/Study/JEE Prep/Modules`. Telegram credentials and the session are stored privately under `~/Library/Application Support/JEEStudyHub` and must never be committed.

## Setup on a Mac

Install Python 3.11 or newer, Tesseract, Tailscale and Ollama. Sign in to Tailscale and make sure the desired Ollama model is installed. The default model is `qwen2.5:3b`. Set `JEEHUB_MODEL` for a manually started dashboard to use a different model.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/install_ocr.py
.venv/bin/python scripts/install_pix2text.py
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m jeehub init
.venv/bin/python -m jeehub index
.venv/bin/python scripts/install.py --host YOUR_TAILSCALE_IP --peer YOUR_IPAD_HOSTNAME
```

Initialization imports the existing local JEE Telegram archive, timetable evidence and historical packet references. It copies the existing authorized Telegram session when available. On a fresh machine without that archive, adapt the private configuration and authenticate Telegram before starting the collector. Set the `taildrop_peer` setting in the local database to the intended personal iPad's Tailscale hostname. Never expose the dashboard to the public internet.

Use Tailscale Serve to open the dashboard over private HTTPS on the same tailnet. Point Serve at the Mac's loopback listener with `tailscale serve --bg http://127.0.0.1:8765`. The dashboard also listens on the configured private tailnet address. The Mac must be awake, signed in and reachable for live work. The awake job prevents system sleep on AC power in supported conditions. Closing a MacBook lid can still put it to sleep. macOS power scheduling is managed separately.

## iPad access and class notes

Open the HTTPS dashboard in Safari while the Mac is reachable. Use **Save offline** to cache today's and tomorrow's available packet, answers and source index. The dashboard also saves available files while it is open. Add the dashboard to the Home Screen for convenient access. Browser storage can be evicted, so Taildrop to the configured iPad is the additional delivery route. Taildrop requires the iPad to be online and may require accepting a file. Offline copies cannot generate packets, answer live questions or open original books on the sleeping Mac. New packets still require an awake hub.

The timetable processes explicit Telegram reschedules and cancellations when a matching event can be identified. Ambiguous notices are shown for review. The dashboard summarizes teacher references and exposes timetable editing. Class notes are read page by page by the locally installed Ollama vision model `gemma4:12b-mlx`. Set `JEEHUB_VISION_MODEL` to another installed vision model if needed. Summaries are generated incrementally, link to the source page, and may contain transcription errors. The notes worker runs every 15 minutes and processes up to three pages per run.

## Typesetting and local diagnostics

The dashboard and newly generated PDFs use locally bundled Fira Sans Condensed. Typeset questions and equations use the light weight. Packet labels, source indexes, answer references and reports use regular or medium. The font is distributed under the SIL Open Font License in `web/fonts/OFL.txt`. Original source crops and printed key pages retain their original lettering. Existing PDFs change only when regenerated.

The local diagram draft worker uses Ollama's `qwen2.5vl:3b` vision model. Install it with `ollama pull qwen2.5vl:3b` and install the `vision-drafts` launch job. The worker produces source-linked, unverified text and vector-diagram drafts in Typesetting. A separate watermarked packet preview can be built there. It may mix unverified draft text with original crops where extraction or diagram reconstruction is unavailable. Its contents require comparison with the sources. The published packet retains original crops until drafts are explicitly compared and approved. The model can omit or misdraw details. Set `JEEHUB_DIAGRAM_MODEL` to use another installed vision model.

The `figure-trace` worker also traces source ink into local vector paths using OpenCV and Tesseract in the Pix2Text environment. It preserves curved outlines that primitive-based model drawings can miss. It produces comparison drafts, not automatic approvals. Tracing can lose shading, labels or fine details, so compare the figure and text with the source before approval. Install the worker with `.venv/bin/python scripts/install.py --only figure-trace`. Draft packet previews prefer traces for questions identified as containing figures.

The optional Pix2Text math reader runs on the Mac with network access disabled during scheduled work. Its setup downloads model weights once using `scripts/install_pix2text.py` (requires uv). Install the launch job with `.venv/bin/python scripts/install.py --only math-reader`. It processes up to six queued crops every five minutes, with bounded retries for failures. The Typesetting panel shows reader counts. Supported output becomes a pending comparison draft only. Unsupported notation remains in the original source. OCR can misread symbols, options and diagrams, so math drafts require source comparison and explicit approval before use. No source pages are uploaded by this worker.

The local typesetting worker screens scans with Tesseract and corroborates eligible plain text with RapidOCR. Both run on the Mac. Mathematical notation and uncertain scans retain their original crops. Unambiguous native PDF prose can be restyled in place while source mathematics and figures remain intact. Install uv before running `scripts/install_ocr.py` on a fresh Mac. In **Tools → Typesetting**, compare existing Ollama drafts with their sources, edit and approve them, and apply approved revisions to an unsubmitted packet. The planner can apply ready revisions to tomorrow's packet once during the 23:30–23:59 IST window. Previous versions are retained.

Each newly rendered packet has a Quality.json audit. The bounded math renderer supports fractions, roots and scripts without running TeX. Diagram primitives are drawn locally. See [RELEASE.md](RELEASE.md) for verification limits and commercial release gates.

```sh
.venv/bin/python -m jeehub doctor
.venv/bin/python -m unittest discover -s tests -v
```

## Simulate a week

Run `.venv/bin/python scripts/simulate_week.py` to create an isolated synthetic week under `~/Study/JEE Prep/StudyHub Simulations`. It exercises the real planner, PDF renderer, upload checker, self-marking, folder routing, daily reports and weekly report. It uses known fixture source pages in place of discovery and OCR, and does not contact Telegram or alter live packets. Results and PDFs are saved in the new simulation folder.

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

Book chapter mapping uses PDF bookmarks and visible headings. Some volumes may remain unmapped until scanned or reviewed. The planner can use another chapter for revision while a chapter's primary material remains unresolved. Historical imports record what was issued, and do not establish that every old question was completed.

OCR can misread mathematical symbols, diagrams or headings. Question crops and chapter matching are best-effort and can require inspection. An official answer key is not synthesized. The separate answer PDF includes original printed key pages when the source exercise and question number can be located. Other entries remain explicitly unverified. Source references are retained in the manifest and answer-key PDFs are excluded from student packets. A missing or ambiguous DPP is reported as a warning. Imported timetable and test dates depend on explicit evidence. A notice without a precise syllabus cannot support chapter-specific planning.

A PDF edit is evidence of changes, not proof of correctness. Automatic routing to Done requires visible edits and a right or wrong self-mark for every question. Otherwise the submission stays in Working. The dashboard also offers explicit completion confirmation. Reports and spaced revision use self-marked results when available. Taildrop delivery depends on the device being online and Tailscale accepting transfers. A received packet may still need to be opened on the iPad. The dashboard provides a second delivery route.

The dashboard is intended for a trusted private Tailscale network. The private HTTPS address supports the offline service worker. Plain HTTP does not. It has same-origin checks for changes and no public authentication layer. Do not port-forward it. The repository contains code only and excludes credentials, databases and student documents.

If a packet is blocked, inspect the planner status and index errors in the dashboard and local logs. The previous published version is preserved when rebuilding. The system retries scheduled jobs after transient failures. Source files and submissions are never deleted by the scheduler.

### Local study assistant

Open **Ask** in the dashboard. The assistant reads the hub's local timetable, teacher homework references, packet records, job status and workflow logs. It can run the existing collection, indexing, planning, review, transfer and notes workflows. Requests run in the background and show their activity in Ask. Common lookups and packet creation use the local records directly for faster responses. Other requests use the configured local Ollama model at `127.0.0.1:11434` (default `qwen2.5:3b`).

Focus changes, timetable edits and replacement of an existing packet require approval in Ask. Replaced packets are retained by the planner. A submitted packet cannot be rebuilt. The assistant can operate the study workflows, but it cannot edit application code or run arbitrary shell commands. If a source is missing or the planner cannot build a valid packet, it reports the failure for investigation. Teacher homework references alone do not establish completion.

### Reviewing annotated packets

On the private Study Desk, open **Check your work**, choose the original packet date and upload the annotated PDF. The Mac must be awake and connected to sync and run its local vision models. Use **Show review** to see incremental suggestions. The same review is available in the Mac dashboard under **Review work**. The local worker checks up to three marked regions per run and retries errors up to three times.

The checker compares the blank and marked copies to read a single selected option, then asks the local model to solve the blank question separately. A visible edit alone does not establish completion or correctness. Numerical, multiple-correct and ambiguous markings need manual review. Model answers and explanations can be wrong even when the model sounds confident. Confirm the student's option and the verified answer to record a result. Confirmed examples can guide later visual readings. This is example-based feedback, not model-weight training. No unverified model score is counted as performance.

### Optional free cloud work checking

Cloudflare Workers AI can read and solve cropped question images using Gemma 4 26B. It is disabled by default. Images are sent to Cloudflare only after explicit local setup. Check account eligibility and use the **Free** plan. Do not upgrade or add paid services if you need zero cost.

Create a Cloudflare API token with Workers AI Read and Edit permissions using the [official setup guide](https://developers.cloudflare.com/workers-ai/get-started/rest-api/). In Terminal on the Mac, run:

```sh
cd ~/Projects/Code/JEEStudyHub
.venv/bin/python -m jeehub cloud-setup
```

The token is entered privately and stored in the Mac's private application folder with owner-only permissions. The Free plan has a daily allowance shared across models. The worker limits itself to 100 calls per UTC day, stops cloud calls on quota/auth errors, and falls back to Ollama if unavailable. A paid account can incur charges, so confirm your account is on Free. The call limit is not a billing limit.

After setup, test one actual marked question with:

```sh
.venv/bin/python -m jeehub cloud-benchmark --day 2026-12-30
```

This sends that question's cropped images to Cloudflare and prints timing and provisional results. It does not record a grade. The Mac must remain awake and connected to run the worker and sync to Study Desk. No model's accuracy or daily coverage is guaranteed.
