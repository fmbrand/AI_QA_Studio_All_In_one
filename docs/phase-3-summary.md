# Phase 3 implementation summary

Phase 3 adds the four QA modules on top of the Phase 2 context engine: Figma Analyzer, Gap Analysis, Test Case Generator and Bug Report Generator. Before Phase 3 started, the six must-fix issues from the Phase 2 audit were fixed (commit `b710a3f`). AI generation is built and tested with a scripted model; with no API key configured it stays off, and every module still works by hand.

## Delivered

| Area | What works |
| --- | --- |
| Figma | Per-project personal access token, checked against Figma, stored Fernet-encrypted (`ENCRYPTION_KEY`), never returned; admin only. Add a file by link, list its frames, import selected frames as PNG together with their text layers |
| Screens | Screenshot upload (PNG/JPEG/WebP, order kept), vision analysis into components (observed / inferred / unknown), loading / empty / error states, flows and open questions. Edit the analysis (components keep their ids), approve with `If-Match`. Without a model, a screen can be described by hand and approved |
| Gap Analysis | One model call per module over approved requirements, approved designs and retrieved document passages. Every gap needs a verified quote (enforced in the database too); confirmed vs assumption; Critical–Low priority; Open → Under review → Accepted / Rejected → Resolved; duplicates merged within a run and flagged across runs; bulk review with stale-version protection |
| Test cases | `TC_###` keys; titles must start with "Verify that" (API and database check); generation by module, requirement, role or test type from approved requirements, approved designs and accepted gaps only; uncited, wrongly titled and document-only cases dropped and counted; immutable versions; bulk approve; XLSX / CSV / PDF export in the default TC ID · Module · Title · Expected Result format, or extended, with spreadsheet formulas neutralised |
| Bug reports | Title required, everything else optional (module, platform, device, actual result, notes, screenshots, recordings). Steps are marked reported or inferred; unknown fields are listed under "needs confirmation" and a report cannot be finalised until they are cleared; a root cause is kept only with a valid citation; two Markdown styles; copy, download, edit, history |
| UI | New project tabs Designs, Gaps, Test cases and Bug reports; the sidebar modules open a project picker; live job progress panels |

## Verification

- Backend: 102 tests (101 pass; the OCR test is skipped where Tesseract is not installed and runs in CI). The 12 new Phase 3 tests use a scripted model and a faked Figma client: token encryption and role checks, frame import with and without a model, images and text layers sent to the model, upload order, approval and edits, gap grounding / dedupe / review, the title rule, generation filters and counters, exports including CSV injection, and bug reports with and without evidence. The OpenAPI-driven isolation suite covers every new route.
- Frontend: strict TypeScript, ESLint and 21 unit tests pass.
- End to end: 7 Playwright tests against the real API and worker, including screenshot upload → manual analysis → approve, and the test case title rule → approve → CSV export.
- Not verified here: a real model run and a real Figma account. No API key or Figma token was available, so screen analysis, gap analysis, generation and bug writing against Claude / OpenAI / Ollama, and the Figma REST calls, are untested until those are configured.

## Deviations and limits

- Exports are built in the request (fine for a few thousand cases; marked as a shortcut to move to a job).
- The PDF export uses the built-in font, so characters outside Latin-1 are replaced.
- Screen recordings are stored as evidence but not sent to the model.
- Test suites exist in the API; the UI groups by module and filters rather than managing suites.

## Next: Phase 4

Automation Center: Playwright script generation from approved test cases, review, and sandboxed runs.
