# Local release and verification

This is a Mac-local packet production system. The dashboard is a private control surface. A passing local check establishes the checks listed here, not a commercial warranty or proof that every question is correct.

## Packet pipeline

1. The planner retains the source file hash, page, question number and crop.
2. Native text is reflowed only when the crop has complete, unambiguous, visible text and no overlapping graphics. Styled or mixed-baseline mathematics is retained as an original crop.
3. The local Ollama vision worker drafts scanned questions and bounded vector figures. Plain prose can be accepted when independent high-confidence OCR agrees exactly and there is no unexplained ink. This is corroboration, not proof. Mathematical and diagram drafts require comparison with the original in **Tools → Typesetting**.
4. The bounded math renderer supports fractions, roots, scripts and a small set of symbols. It does not execute TeX. Diagrams use line, rectangle, circle and label primitives. Unsupported material stays in its original form.
5. The PDF text is round-tripped. If verification fails, the renderer retries with original crops. Each packet contains a separate Quality.json audit with source keys, revision hashes, render modes and fallback reasons. Source hashes are checked before rebuilding.
6. Reviewed drafts can be applied to an unsubmitted packet in the dashboard. At 23:30–23:59 IST the planner can apply ready revisions once to tomorrow's unsubmitted packet. Prior versions are retained. The transfer worker sends updated versions when the iPad is reachable.

Drafts are local and can be slow. Model errors, unsupported notation and unclear scans leave the original in place. Review the source and comparison PDF before approving a draft. No generated answer is certified by the typesetter.

## Mac checks

Run from the repository with the project environment active.

```sh
.venv/bin/python -m jeehub doctor
.venv/bin/python -m unittest discover -s tests -v
node --check web/app.js
node --check web/sw.js
```

The dashboard also provides **System → Run local diagnostics**. The diagnostic checks local services, storage, the vision model, OCR and a math PDF round-trip. It cannot establish sleep-free operation, source correctness or iPad delivery. Keep the Mac awake and reachable for live work. Preserve backups of the study directory and the private Telegram configuration.

## Commercial release gates

Before distributing or selling, independently complete these checks.

- Obtain rights to reproduce and redistribute all source material and adapted questions. Keep source provenance and permissions per title. Personal study files do not establish commercial rights.
- Review PyMuPDF's [AGPL or commercial licensing](https://pymupdf.io/licensing) and the applicable licenses for every dependency. A proprietary distribution may require a commercial license or another compliant arrangement.
- Review the [Gemma terms](https://ai.google.dev/gemma/terms) for the selected model and any redistributed weights. Check the terms for every other model used.
- Benchmark transcription and diagram fidelity against a representative, independently reviewed corpus. Track false acceptance, fallback rate and processing time. Include diagrams, equations, options, scans and answer-key alignment.
- Test fresh Mac installations, upgrades, restore, low disk space, model outages, sleep and network interruptions. Validate the iPad upload and offline workflows on actual devices.
- Establish access control, data isolation, retention and support procedures for each customer. The current dashboard is intended for a trusted private tailnet. It is not a public multi-tenant service.

The current code and tests support a local pilot. Commercial readiness remains unproven until these gates are met.
