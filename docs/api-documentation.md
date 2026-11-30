# API documentation

The live, complete reference is the OpenAPI schema served by the API: **http://localhost:8000/api/docs** (Swagger UI) and `/api/openapi.json`. This page covers the conventions and lists the Phase 1 endpoints.

## Conventions

- Base path: `/api/v1`. JSON in and out, except uploads (`multipart/form-data`) and downloads.
- Auth: `Authorization: Bearer <access token>`. Obtain tokens from register, login or refresh. The refresh token travels only in the `aiqa_refresh` httpOnly cookie (send requests with credentials).
- Success envelope:

  ```json
  { "data": { ... }, "meta": { "request_id": "…", "page": null } }
  ```

- Lists use cursor pagination: `?limit=50&cursor=<next_cursor>`; `meta.page = { cursor, next_cursor, limit }`. `limit` is capped at 200.
- Errors are RFC 9457 problem details (`application/problem+json`):

  ```json
  { "type": "https://errors.ai-qa-studio.dev/version_conflict", "title": "Precondition Failed", "status": 412,
    "detail": "This item was changed by someone else…", "code": "version_conflict", "request_id": "…",
    "errors": [{ "field": "name", "message": "…" }] }
  ```

- Optimistic concurrency: `PATCH` on projects and modules requires `If-Match: "<version>"` (428 without it, 412 if stale). Responses carry `ETag`.
- Every response has `X-Request-ID` (echoed if you send a valid one).

## Common error codes

| Status | Code | Meaning |
| --- | --- | --- |
| 401 | `unauthorized`, `invalid_credentials`, `invalid_refresh_token` | Missing/invalid token or bad sign-in |
| 403 | `forbidden`, `owner_required` | Member, but role too low |
| 404 | `not_found`, `user_not_found` | Missing, or a project you are not a member of |
| 409 | `project_archived`, `duplicate_document`, `email_taken`, `already_member`, `last_owner`, `module_exists`, `no_change`, `documents_not_indexed`, `already_processing` | Conflicts with current state |
| 412 / 428 | `version_conflict` / `precondition_required` | Concurrency check |
| 413 | `file_too_large` | Over `MAX_UPLOAD_MB` |
| 415 | `unsupported_file_type` | Extension not allowed, or content does not match it |
| 422 | `validation_error`, `empty_file`, `invalid_json`, `unknown_modules` | Invalid input |
| 423 | `account_locked` | Too many failed sign-ins |
| 429 | `rate_limited` | Slow down; see `Retry-After` |
| 503 | `ai_not_configured` | No language model is configured (`LLM_PROVIDER=none`) |

## Endpoints

Minimum role per project route in brackets.

### Auth and account

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/auth/register` | `{email, name, password}` → 201 tokens + refresh cookie |
| POST | `/auth/login` | `{email, password}` → tokens + refresh cookie |
| POST | `/auth/refresh` | Cookie → new tokens, rotated cookie |
| POST | `/auth/logout` | Revokes the refresh token → 204 |
| GET | `/me` | User and project memberships |
| PATCH | `/me` | `{name}` |
| POST | `/me/password` | `{current_password, new_password}` → 204, signs out all sessions |

### Projects, roles and members

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/roles` | Role catalogue |
| GET | `/projects` | `?status=active\|archived&q=&cursor=&limit=` — only projects you belong to |
| POST | `/projects` | `{name, platform, description?, project_type?, application_url?, business_domain?, tech_stack?}`; you become Owner |
| GET | `/projects/{id}` [Viewer] | Includes `my_role` and `stats` |
| PATCH | `/projects/{id}` [Admin] | Requires `If-Match` |
| POST | `/projects/{id}/archive`, `/restore` [Admin] | |
| DELETE | `/projects/{id}` [Owner] | Soft delete |
| GET | `/projects/{id}/members` [Viewer] | |
| POST | `/projects/{id}/members` [Admin] | `{email, role}`; account must exist; only owners grant Owner |
| PATCH | `/projects/{id}/members/{user_id}` [Admin] | `{role}`; the last owner cannot be demoted |
| DELETE | `/projects/{id}/members/{user_id}` [Viewer for self, Admin for others] | Leave or remove |

### Modules

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/projects/{id}/modules` [Viewer] | Each with `connected_module_ids` |
| POST | `/projects/{id}/modules` [QA Engineer] | `{name, description?}`; names unique per project (case-insensitive) |
| GET | `/projects/{id}/modules/{module_id}` [Viewer] | |
| PATCH | `/projects/{id}/modules/{module_id}` [QA Engineer] | Requires `If-Match` |
| DELETE | `/projects/{id}/modules/{module_id}` [Admin] | |
| PUT | `/projects/{id}/modules/{module_id}/connections` [QA Engineer] | `{to_module_ids: []}` replaces outgoing connections |

### Documents and files

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/projects/{id}/documents` [QA Engineer] | Multipart: `file`, `kind?`, `title?`, `module_id?` → 201 `{document, job}` |
| GET | `/projects/{id}/documents` [Viewer] | `?kind=&module_id=&q=&cursor=&limit=` |
| GET | `/projects/{id}/documents/{doc_id}` [Viewer] | With all versions and `index` (`chunk_count`, `char_count`, `pages`, `ocr_pages`, `warnings`) |
| PATCH | `/projects/{id}/documents/{doc_id}` [QA Engineer] | `{title?, kind?, module_id?, clear_module?}` |
| DELETE | `/projects/{id}/documents/{doc_id}` [QA Engineer] | Soft delete |
| POST | `/projects/{id}/documents/{doc_id}/versions` [QA Engineer] | Multipart `file` → new version |
| GET | `/projects/{id}/documents/{doc_id}/extractions` [Viewer] | Extracted text and metadata (pages, OCR pages, warnings) |
| POST | `/projects/{id}/documents/{doc_id}/reprocess` [QA Engineer] | Re-parse and re-index the current version → 202 job |
| GET | `/projects/{id}/documents/{doc_id}/versions/{version_id}/download-url` [Viewer] | `{url, expires_in}` signed link |
| GET | `/files/{token}` | Streams the file; token is short-lived and user-bound |

### Context engine and AI

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/ai/status` | Active language model, embedding model and OCR; never returns keys |
| POST | `/projects/{id}/context/search` [Viewer] | `{query, module_ids?, expand_connected? = true, k? = 8}` → passages with document, version, page/sheet, char range, `score`, `similarity`, `lexical_rank` |

### Requirements

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/projects/{id}/requirements` [Viewer] | `?status=&type=&priority=&module_id=&q=&cursor=&limit=`; each item has `key`, `status`, `current` (latest version), `approved_version_no`, `possible_duplicate_key` |
| POST | `/projects/{id}/requirements` [QA Engineer] | Manual: `{type, title, description?, module_id?, feature?, user_role?, priority?, acceptance_criteria?}` → 201, next `REQ-###`, draft |
| GET | `/projects/{id}/requirements/{req_id}` [Viewer] | With every version; `ETag` = current version number |
| PATCH | `/projects/{id}/requirements/{req_id}` [QA Engineer] | Requires `If-Match`. Any changed field creates a new version; `change_reason?`, `clear_module?`. An approved requirement returns to draft |
| POST | `/projects/{id}/requirements/{req_id}/approve` [QA Engineer] | Approves the current version |
| POST | `/projects/{id}/requirements/{req_id}/reject` [QA Engineer] | `{reason?}` |
| POST | `/projects/{id}/requirements/bulk-status` [QA Engineer] | `{items: [{id, version}], status: approved\|rejected, reason?}` → `{changed, skipped, stale}`; rows whose version moved on are reported in `stale`, not changed |
| DELETE | `/projects/{id}/requirements/{req_id}` [QA Engineer] | Soft delete; the key is never reused |
| GET | `/projects/{id}/requirements/{req_id}/diff?from=1&to=2` [Viewer] | Changed fields and a unified diff of the description |
| POST | `/projects/{id}/requirements/extract` [QA Engineer] | `{document_ids, instructions?}`, optional `Idempotency-Key` header → 202 job. Documents must be indexed. The job result reports `created`, `keys`, `discarded_uncited`, `merged_duplicates`, `possible_duplicates`, `open_questions` |

### Figma Analyzer (Phase 3)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/projects/{id}/figma` [Viewer] | `{connected, handle, connected_at, files: [{id, file_key, name, frames: [{node_id, name, page}]}]}`. The token is never returned |
| POST | `/projects/{id}/figma/connect` [Admin] | `{token}` (Figma personal access token). Checked against Figma, stored Fernet-encrypted. 503 `encryption_not_configured` without `ENCRYPTION_KEY` |
| DELETE | `/projects/{id}/figma/connect` [Admin] | Removes the stored token |
| POST | `/projects/{id}/figma/files` [QA Engineer] | `{url}` → the file's top-level frames. 409 when Figma is not connected |
| POST | `/projects/{id}/figma/files/{file_id}/import` [QA Engineer] | `{node_ids (≤50), module_id?}` → 202 job: frames rendered as PNG with their text layers, then analysed if a model is configured |
| GET | `/projects/{id}/design-screens` [Viewer] | `?module_id=&status=`; in flow order; `component_count`, `unknown_count` |
| POST | `/projects/{id}/design-screens` [QA Engineer] | Multipart `files` (PNG/JPEG/WebP, ≤30, order kept), `module_id?` → `{screens, job}` (job is null when no model is configured) |
| POST | `/projects/{id}/design-screens/analyze` [QA Engineer] | `{screen_ids}` → 202 job |
| GET | `/projects/{id}/design-screens/{sid}` [Viewer] | With `components` (each `basis` ∈ observed, inferred, unknown), `states`, `flows`, `open_questions` |
| PATCH | `/projects/{id}/design-screens/{sid}` [QA Engineer] | `If-Match`. Components are matched by `id` (kept), sent without id (created) or left out (removed). An approved, pending or failed screen becomes a draft |
| POST | `/projects/{id}/design-screens/{sid}/approve` [QA Engineer] | `If-Match`; drafts only. Approved screens feed gaps and test cases |
| DELETE | `/projects/{id}/design-screens/{sid}` [QA Engineer] | Soft delete |
| GET | `/projects/{id}/design-screens/{sid}/image-url` [Viewer] | Short-lived signed URL |

### Gap Analysis (Phase 3)

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/projects/{id}/gap-analysis` [QA Engineer] | `{module_ids?, include_designs?, instructions?}` → 202 `{analysis_id, job}`. 503 `ai_not_configured` without a model. One model call per module over approved requirements, approved designs and retrieved passages. Result: `created`, `discarded_unevidenced`, `merged_duplicates`, `possible_duplicates` |
| GET | `/projects/{id}/gap-analyses` [Viewer] | Past runs with scope and summary |
| GET | `/projects/{id}/gaps` [Viewer] | `?status=&priority=&basis=&category=&module_id=&analysis_id=&q=` |
| GET, PATCH, DELETE | `/projects/{id}/gaps/{gid}` | PATCH needs `If-Match`: title, description, impact, suggestion, priority, category, basis, module, `status` ∈ open, under_review, accepted, rejected, resolved, `resolution_note` |
| POST | `/projects/{id}/gaps/bulk-status` [QA Engineer] | `{items: [{id, version}], status}` → `{changed, skipped, stale}` |

Every gap has a `GAP-###` key, a `basis` (confirmed or assumption) and `evidence`: at least one verified quote from a requirement, design component or document passage.

### Test Case Generator (Phase 3)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/projects/{id}/test-cases` [Viewer] | `?status=&module_id=&suite_id=&test_type=&priority=&requirement_id=&q=` |
| POST | `/projects/{id}/test-cases` [QA Engineer] | Manual: `{title, expected_result, module_id?, test_type?, priority?, user_role?, preconditions?, steps?}`. 422 `invalid_title` unless the title starts with "Verify that" |
| POST | `/projects/{id}/test-cases/generate` [QA Engineer] | `{module_ids?, requirement_ids?, roles?, test_types?, include_gaps?, max_count (1–100), instructions?}`, optional `Idempotency-Key` → 202 job. Uses approved requirements, approved designs and accepted gaps only. Cases without a valid citation, with a wrong title, or backed only by document passages are dropped and counted in the result |
| GET, PATCH, DELETE | `/projects/{id}/test-cases/{cid}` | GET includes every version; PATCH needs `If-Match` and creates a new version (approved → draft) |
| POST | `/projects/{id}/test-cases/{cid}/approve`, `/reject` | `If-Match` |
| POST | `/projects/{id}/test-cases/bulk-status` | `{items: [{id, version}], status}` |
| POST | `/projects/{id}/test-cases/export` [Viewer] | `{format: xlsx\|csv\|pdf, columns: default\|extended, status?, module_id?, suite_id?, test_type?, q?}`. Default columns: TC ID, Module, Title, Expected Result. Cells starting with `= + - @` are neutralised. `X-Row-Count` header |
| GET, POST | `/projects/{id}/test-suites` | List or create suites |

### Bug Report Generator (Phase 3)

| Method | Path | Notes |
| --- | --- | --- |
| POST | `/projects/{id}/bugs/generate` [QA Engineer] | Multipart: `title` (required), `module_id?`, `platform?`, `device?`, `actual?`, `notes?`, `style` ∈ professional, bug_report, `files?` (≤10 screenshots or MP4/MOV/WebM recordings) → 202 `{bug, job}`. Up to 5 screenshots are sent to the model; recordings are stored as evidence only |
| GET | `/projects/{id}/bugs` [Viewer] | `?status=&severity=&priority=&module_id=&q=` |
| GET, PATCH, DELETE | `/projects/{id}/bugs/{bid}` | PATCH needs `If-Match`. `status: final` is refused (409 `needs_confirmation`) while fields still need confirmation |
| GET | `/projects/{id}/bugs/{bid}/export?style=` [Viewer] | Markdown in either style |
| GET | `/projects/{id}/bugs/{bid}/attachments/{aid}/url` [Viewer] | Short-lived signed URL |

Steps are `{text, basis: reported|inferred}`. Without evidence every step is `inferred` and `steps` is listed in `needs_confirmation`; without a platform or device the environment reads "Needs confirmation". A root cause is kept only when it cites a real source.

### Automation (Phase 4)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/projects/{id}/environments` [Viewer] | Secret names only, never values; `authorized` |
| POST | `/projects/{id}/environments` [Admin] | `{name, base_url, allowed_hosts?, capture?, secrets?: {E2E_NAME: value}}` |
| PATCH | `/projects/{id}/environments/{eid}` [Admin] | `If-Match`; `secrets: {name: null}` removes one; a new URL or host list revokes authorization |
| POST | `/projects/{id}/environments/{eid}/authorize` [Admin] | `{authorized}` with `If-Match` |
| DELETE | `/projects/{id}/environments/{eid}` [Admin] | Also wipes its secrets |
| GET | `/projects/{id}/automation/scripts` [Viewer] | `?status=`; `uncovered` = selected TCs with no test titled with their key; `violation_count` |
| POST | `/projects/{id}/automation/scripts` [QA Engineer] | Manual: `{name, test_case_ids (approved only), files: [{path, content}]}` |
| POST | `/projects/{id}/automation/generate` [QA Engineer] | `{test_case_ids (≤30, approved), environment_id?, name?, instructions?}`, optional `Idempotency-Key` → 202 job; secret names are sent to the model, never values |
| GET, PATCH, DELETE | `/projects/{id}/automation/scripts/{sid}` | GET has files, violations, tests, versions; PATCH (`If-Match`) with `files` creates a new version and returns an approved script to draft |
| POST | `/projects/{id}/automation/scripts/{sid}/approve`, `/reject` | `If-Match`; approve is refused (409 `script_unsafe`) while the version has violations |
| POST | `/projects/{id}/automation/scripts/{sid}/explain` | 202 job; stores an explanation on the version |
| GET | `/projects/{id}/automation/scripts/{sid}/download` | Zip of the current version |
| POST | `/projects/{id}/automation/execute` [QA Engineer] | `{script_id, environment_id}` → 202 run. 503 `sandbox_not_configured`, 409 `script_not_approved` / `environment_not_authorized` |
| GET | `/projects/{id}/automation/runs`, `/runs/{rid}` | Detail has `results` with artifacts and analysis, and the redacted log |
| POST | `/projects/{id}/automation/runs/{rid}/cancel` | Queued runs only |
| GET | `/projects/{id}/automation/runs/{rid}/report` | Markdown execution report |
| POST | `/projects/{id}/automation/results/{res}/analyze` | 202 job (failed tests only); evidence quotes are verified against the error, snapshot and code |
| POST | `/projects/{id}/automation/results/{res}/bug` | Draft bug from the recorded failure; 409 `bug_exists` |
| GET | `/projects/{id}/automation/results/{res}/artifacts/{aid}/url` | Short-lived signed URL |
| POST | `/projects/{id}/automation/explore` [QA Engineer] | `{environment_id, start_path, goal}` → 202 session (needs a model and the sandbox) |
| GET | `/projects/{id}/automation/explore`, `/explore/{xid}` | Detail has every action |
| POST | `/projects/{id}/automation/explore/{xid}/actions/{aid}/approve`, `/reject` | Decide a pending step |
| POST | `/projects/{id}/automation/explore/{xid}/stop` | End a session |

`GET /ai/status` also reports `sandbox: {configured, engine, image}`. The dashboard totals include `test_cases`,
`approved_test_cases`, `gaps`, `open_gaps`, `bug_reports`, `automation_runs`, `passed_runs` and `failed_runs`.

### Traceability, impact and analytics (Phase 5)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/projects/{id}/traceability` [Viewer] | `?module_id=&status=&uncovered=true`; rows per requirement with designs, gaps, test cases (`cited_version`, `outdated`), bugs, scripts (last run); `summary` |
| GET | `/projects/{id}/traceability/requirements/{rid}` | One requirement's trace |
| POST | `/projects/{id}/requirements/{rid}/impact` [QA Engineer] | `{from_version?}` (default: last approved, else previous) → analysis with `impact` and review items; 409 `nothing_changed` at version 1 |
| GET | `/projects/{id}/impact-analyses`, `/impact-analyses/{aid}` | `?requirement_id=` |
| POST | `/projects/{id}/impact-analyses/{aid}/suggest` | 202 job (needs a model): adds `update` and `new` items; unknown keys and titles not starting with "Verify that" are dropped |
| POST | `/projects/{id}/impact-analyses/{aid}/suggestions/{sid}` | `{action}`: review → keep, obsolete, dismiss; update → apply, dismiss; new → create, dismiss |
| GET | `/projects/{id}/analytics` [Viewer] | `?module_id=&from=&to=&status=` (default last 30 days, at most 366): totals, `bug_severity`, `gap_priority`, `module_coverage`, `execution_trend` |

Test cases accept `requirement_ids` on create and update to link requirements by hand.

### Collaboration (Phase 5)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/projects/{id}/comments?entity_type=&entity_id=` [Viewer] | `{comments, assignee}` |
| POST | `/projects/{id}/comments` [Viewer] | `{entity_type, entity_id, body, mentions?}`; mentions must be members (422 `invalid_mention`) and are notified, as is the reviewer |
| PATCH, DELETE | `/projects/{id}/comments/{cid}` | Own comments only (403 otherwise) |
| PUT | `/projects/{id}/assignments` [QA Engineer] | `{entity_type, entity_id, assignee_id \| null}`; notifies the reviewer |
| GET | `/me/assignments` | What you were asked to review, across your projects |
| GET | `/notifications?unread=` | `{unread, items}` |
| POST | `/notifications/read?notification_id=` | One, or all when omitted |

### GitHub and CI (Phase 5)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/projects/{id}/github` [Viewer] | Repository, base branch, folder, login; never the token |
| PUT, DELETE | `/projects/{id}/github` [Admin] | `{token, repository, base_branch?, path?}`; checks the token can push |
| POST | `/projects/{id}/automation/scripts/{sid}/github` [QA Engineer] | Approved version only → `{pr_url, pr_number, branch, script_version}` |
| GET | `/projects/{id}/automation/scripts/{sid}/github` | Past pushes |
| GET, POST | `/projects/{id}/ci-tokens` [Admin] | POST `{name}` returns the token once |
| DELETE | `/projects/{id}/ci-tokens/{tid}` [Admin] | Revoke |
| POST | `/ci/runs` | **CI token only** (`Bearer aiqa_ci_…`). Multipart: `script_key`, `script_version`, `report` (Playwright JSON, ≤ 20 MB), `commit_sha?`, `run_url?` (https), `environment?` → `{run, status, totals}` |

### Installation settings (super admin only)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/admin/llm` | Active model settings, `source` ∈ settings, environment; `key_set` and the last four characters, never the key |
| PUT | `/admin/llm` | `{provider: none\|anthropic\|openai\|ollama, model, auth_mode: api_key\|account, api_key?, base_url?, effort}`; an empty `api_key` keeps the stored one (same provider only). 422 `api_key_required`, `model_required` |
| DELETE | `/admin/llm` | Back to the environment settings |
| POST | `/admin/llm/test` | One tiny call with the active settings → `{ok, provider, model, latency_ms, message}` |

Others get 403. Super admins are made on the server with `scripts/superadmin.py`.

MCP connector (a user's own Claude app, Pro/Max): `GET`, `POST {name}` (returns the token once, `aiqa_mcp_…`) and
`DELETE /{id}` on `/me/connector-tokens`. `POST /mcp` is MCP Streamable HTTP (stateless, JSON responses) and accepts
only connector tokens; a browser `Origin` not in `CORS_ORIGINS` gets 403. Tools: `list_projects`, `get_project`,
`list_requirements`, `get_requirement`, `search_documents`, `list_test_cases`, `list_gaps` (any member) and
`create_test_cases` (QA engineer+, up to 50 drafts with `origin: ai`, all or nothing).

Every user can manage their own Claude key: `GET`, `PUT {api_key}` (must start with `sk-ant-`, 422 `invalid_key`),
`DELETE` on `/me/ai-key` (returns `key_set` and the last four characters only), and `POST /me/ai-key/test`. AI tasks run
on the key of the user who started them; `/ai/status` reports `source: personal` for that user.

### Jobs, activity, dashboard, health

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/projects/{id}/jobs` [Viewer] | 20 most recent |
| GET | `/jobs/{job_id}` | Visible to members of the job's project |
| POST | `/jobs/{job_id}/cancel` | QA Engineer; queued jobs only |
| GET | `/projects/{id}/activity` [Viewer] | Paginated audit trail with actor names |
| GET | `/dashboard` | Totals (including requirements and approved requirements), recent activity and jobs across your projects |
| GET | `/health` | Database connectivity |
