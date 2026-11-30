# Database schema (Phases 1–5)

PostgreSQL, managed only through Alembic migrations (`backend/app/database/migrations`). UUID v7 primary keys, `created_at`/`updated_at` timestamps, foreign keys with explicit `ON DELETE` behaviour. CI runs `alembic check` to fail on drift between models and migrations.

```mermaid
erDiagram
  users ||--o{ refresh_tokens : has
  users ||--o{ project_members : joins
  roles ||--o{ project_members : grants
  projects ||--o{ project_members : has
  projects ||--o{ modules : contains
  modules ||--o{ module_connections : from
  modules ||--o{ module_connections : to
  projects ||--o{ uploaded_documents : owns
  modules |o--o{ uploaded_documents : tags
  uploaded_documents ||--o{ document_versions : versions
  document_versions ||--o{ document_extractions : yields
  projects ||--o{ jobs : queues
  projects ||--o{ activity_logs : audits
  users ||--o{ activity_logs : acts
  document_versions ||--o{ context_chunks : indexed_as
  projects ||--o{ requirements : defines
  requirements ||--o{ requirement_versions : versions
  requirements |o--o| requirements : possible_duplicate_of
  projects ||--o{ key_counters : numbers
  ai_prompt_versions ||--o{ ai_generations : used_by
  jobs ||--o{ ai_generations : runs
  ai_generations |o--o{ requirement_versions : produced
```

## Tables

| Table | Purpose | Key columns and rules |
| --- | --- | --- |
| `users` | Accounts | Unique `lower(email)`; Argon2id `password_hash`; `failed_login_count`, `locked_until` for lockout; `is_superadmin` (platform flag, unused in Phase 1) |
| `refresh_tokens` | Rotating refresh tokens | Unique `token_hash` (SHA-256); `family_id` links rotations; `revoked_at`, `replaced_by_id` |
| `roles` | Owner, Admin, QA Engineer, Viewer | Seeded by the migration with fixed IDs; `rank` 40/30/20/10 |
| `projects` | A software project | `platform` ∈ web, android, ios, api, multi_platform; `status` ∈ active, archived; `tech_stack` text[]; `version` for optimistic concurrency; `deleted_at` soft delete |
| `project_members` | Per-project role | Unique `(project_id, user_id)` |
| `modules` | Product areas | Unique `(project_id, lower(name))`; `version` |
| `module_connections` | Directed module graph | Unique pair; check `from <> to`; cascades when a module is deleted |
| `uploaded_documents` | A document in a project | `kind` ∈ requirement, design, business_logic, api_spec, test_cases, screenshot, other; optional `module_id` (set null on module delete); `current_version_id`; `deleted_at` |
| `document_versions` | Immutable file versions | Unique `(document_id, version)`; `sha256` indexed with `project_id` for duplicate detection; `storage_key`; `processing_status` ∈ queued, processing, processed, stored, failed |
| `document_extractions` | Extracted text per version | `extractor`, `text`, `char_count`, `meta` (pages, `ocr_pages`, `warnings`, sheets, CSV columns). Citations point into `text` by character offsets |
| `context_chunks` | Searchable passages (Phase 2) | `content`, `page` / `sheet`, `char_start` / `char_end` into the extraction text, `embedding vector(384)` (cosine, exact search per project), generated `content_tsv` (GIN), `embedding_model` |
| `requirements` | Stable requirement identity (Phase 2) | Unique `(project_id, key)` e.g. `REQ-001`; `status` ∈ draft, approved, rejected; `current_version_id` / `current_version_no`; `approved_version_id`; `possible_duplicate_of`; `reviewed_by/at`, `rejection_reason`; `deleted_at` |
| `requirement_versions` | Immutable requirement revisions | Unique `(requirement_id, version)`; `type` (10 kinds), `title`, `description`, `module_id`, `feature`, `user_role`, `priority`, `acceptance_criteria` (JSON), `source_refs` (JSON: document, version, page/sheet, char range, quote), `origin` ∈ ai, manual, edit; `confidence`; `change_reason`; `ai_generation_id` |
| `key_counters` | Per-project key sequences | Primary key `(project_id, scope)`; incremented atomically with `INSERT … ON CONFLICT … RETURNING`; values are never reused |
| `ai_prompt_versions` | Prompt versions as shipped | Unique `(task, version, template_hash)` |
| `ai_generations` | One row per model call | `task`, `prompt_version_id`, `provider`, `model`, `status` ∈ succeeded, failed, invalid_output; `attempt`, tokens, `latency_ms`, `error`, `provider_request_id`, `retrieved_chunk_ids` |
| `figma_connections` | One per project (Phase 3) | `token_encrypted` (Fernet), `figma_handle`; never returned by the API |
| `figma_files` | Linked Figma files | `file_key`, `name`, `frames` JSON (node id, name, page) |
| `design_screens` | A screenshot or imported frame | `source` ∈ upload, figma; `position` (flow order); `storage_key`; `status` ∈ pending, analyzing, draft, approved, failed; `summary`, `states`, `flows`, `open_questions`; `version`; `deleted_at` |
| `design_components` | Components of a screen | `type`, `basis` ∈ observed, inferred, unknown; `expected_behavior`, `user_actions`, `validations`, `edge_cases`, `missing_information` |
| `gap_analyses` | One gap-analysis run | `job_id`, `scope`, `summary` |
| `gaps` | A gap | Unique `(project_id, key)` e.g. `GAP-001`; `category`, `priority`, `basis` ∈ confirmed, assumption; `evidence` JSON (check: never empty); `status` ∈ open, under_review, accepted, rejected, resolved; `possible_duplicate_of`; `version` |
| `test_suites` | Groups of test cases | Per project |
| `test_cases`, `test_case_versions` | Stable identity plus immutable versions, like requirements | Key `TC_001`; version check `title LIKE 'Verify that %'`; `source_refs` JSON; `status` ∈ draft, approved, rejected |
| `bug_reports` | A generated bug report | Key `BUG-001`; reported inputs kept apart from generated fields; `steps` and `preconditions` JSON `{text, basis}`; `severity`, `priority` (P0–P3); `needs_confirmation`; `style`; `status` ∈ generating, draft, final, failed; `version` |
| `attachments` | Evidence files on bug reports and run artifacts | `entity_type` ∈ bug_report, automation_result; `storage_key`, `content_type`, `size_bytes` |
| `impact_analyses` | A requirement change and what it touches (Phase 5) | `requirement_id`, `from_version`, `to_version`, `impact` (snapshot), `suggestions` (items with `kind` ∈ review, update, new and a `decision`), `status` ∈ ready, suggesting, failed, closed |
| `comments` | Discussion on an artifact | `entity_type` ∈ requirement, gap, test_case, bug_report, automation_script, design_screen; `entity_id`, `author_id`, `body`, `mentions` (uuid[]), `edited_at`, `deleted_at` |
| `assignments` | One reviewer per artifact | Unique `(entity_type, entity_id)`; `assignee_id`, `assigned_by` |
| `notifications` | A user's inbox | `kind` ∈ mention, assignment, comment; `entity_type`, `entity_id`, `summary`, `read_at` |
| `github_connections` | One repository per project | `repository`, `base_branch`, `path`, `token_encrypted` (never returned), `github_login` |
| `github_pushes` | Suites pushed as pull requests | `script_version`, `branch`, `commit_sha`, `pr_number`, `pr_url` |
| `llm_settings` | The installation's language model, set by a super admin (one row; overrides the environment) | `provider`, `model`, `auth_mode` ∈ api_key, account; `api_key_encrypted` (never returned), `key_hint`, `base_url`, `effort`, `updated_by` |
| `user_ai_keys` | A user's own Anthropic key, used for the AI tasks they start | `user_id` (unique), `api_key_encrypted` (never returned), `key_hint` |
| `connector_tokens` | A user's Claude app connection (MCP) | `user_id`, `name`, `prefix`, `token_hash` (SHA-256, unique), `last_used_at`, `revoked_at` |
| `ci_tokens` | CI result reporting | `token_hash` (SHA-256, unique), `prefix`, `last_used_at`, `revoked_at` |
| `test_environments` | Where automation may run (Phase 4) | `base_url`, `allowed_hosts`, `secret_names`, `secrets_encrypted` (Fernet JSON, never returned), `capture`, `authorized_by/at`, `version`; unique `(project_id, lower(name))` |
| `automation_scripts`, `automation_script_versions` | A Playwright suite and its immutable versions | Key `AUTO-001`; `test_case_ids`; `approved_version_id` is what runs; versions hold `files`, `violations`, `assumptions`, `test_case_versions`, `explanation`, `origin` ∈ ai, manual, edit |
| `automation_runs` | One sandbox or CI execution | Key `RUN-001`; `script_version_id`, `environment_id`; `status` ∈ queued, running, passed, failed, error, cancelled; `source` ∈ sandbox, ci (CI runs have no environment, but `ci_url`, `commit_sha`, `ci_environment`); `totals`, `duration_ms`, `exit_code`, redacted `log` |
| `automation_results` | One test in a run | `status` (Playwright's), `error_message`/`error_stack`, `artifacts` (attachment ids), `analysis` (AI, evidence-checked), `test_case_id`, `bug_id` |
| `explore_sessions`, `explore_actions` | Explore agent runs and the log of every tool call | Sessions: `start_url`, `goal`, `status`, `findings`, `summary`; actions: `tool`, `arguments` (placeholders, never secret values), `needs_approval`, `status` ∈ executed, failed, pending, approved, rejected, blocked, expired, `decided_by/at` |
| `jobs` | Background work and its queue | `status` ∈ queued, running, succeeded, failed, cancelled; `progress`, `stage`, `attempts`, `locked_at`; JSON `input` / `result` |
| `activity_logs` | Append-only audit trail | `action`, `entity_type`, `entity_id`, `summary`, changed-field `before` / `after`, `request_id` |

## Indexes

- `(project_id, created_at)` on documents, jobs and activity for the paginated lists.
- `(status, created_at)` on jobs for the worker's claim query; `(status, created_at)` on projects.
- `(project_id, sha256)` on document versions for duplicate detection.
- Unique functional indexes on `lower(users.email)` and `(modules.project_id, lower(modules.name))`.
- `context_chunks`: GIN on `content_tsv`, `(project_id, document_version_id, chunk_index)`. No vector index: migration `0003` dropped the global HNSW index because filtering it by project lost results.
- `requirements`: `(project_id, status)`, `(project_id, created_at)`; `requirement_versions`: `(project_id, module_id)`.

The `vector` extension is created by migration `0002_context_engine`; the database must have pgvector installed (the `pgvector/pgvector` image does; locally see the setup guide).

## Deletion behaviour

- Projects and documents are soft-deleted (`deleted_at`) and disappear from every query. A purge job (Phase 6) removes rows and files after 30 days.
- Modules are hard-deleted; their connections cascade and documents keep existing without a module.
- Requirements are soft-deleted; their keys stay reserved. Chunks and extractions of a version are replaced when it is reprocessed and removed with the document version.
- Deleting a user cascades their memberships and tokens; activity rows keep `actor_id = NULL`.

## Coming in later phases

Traceability links are derived from the artifacts instead of a `trace_links` table (see the architecture). Project snapshots and the purge job are Phase 6.
