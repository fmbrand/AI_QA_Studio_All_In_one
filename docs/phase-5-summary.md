# Phase 5 implementation summary

Phase 5 adds the advanced features: requirement traceability, change impact analysis, regression suggestions, QA
analytics, GitHub integration and team collaboration. Decisions taken before starting: GitHub pushes approved suites
as pull requests with an Actions workflow that reports results back through a project CI token; authentication is a
fine-grained token per project, stored encrypted; collaboration means comments, @mentions, reviewers and an in-app
inbox. AI suggestions are tested with a scripted model and stay off until a key is configured; everything else works
without one.

## Delivered

| Area | What works |
| --- | --- |
| Traceability | Per requirement: design components, gaps, test cases (approved count, cited version), bugs, automation scripts and their last run, derived from what each artifact already records so links cannot drift. Coverage and automation summary; filters by module, status and "not covered". Test cases can be linked to requirements by hand |
| Outdated tests | A test case citing an older requirement version is flagged until it is updated or a reviewer keeps it as still valid |
| Change impact | For a requirement change: field diff, direct and connected modules, test cases, scripts to re-check, gaps and bugs. Each outdated test case becomes an item to keep, mark obsolete or postpone |
| Regression suggestions | With a model: rewritten test cases and new regression scenarios, kept only when they name linked cases and use "Verify that" titles. Applying creates a new test case version back in draft; creating makes a draft citing the new requirement version. Approved work is never overwritten |
| Analytics | Project report from stored data: requirements, coverage, test cases, gaps, bugs, runs and pass rate; charts for executions per day, automation success rate, bugs by severity, gaps by priority and coverage by module, each with a table view; filters by module, date range and status. Dashboard totals now include test cases, gaps, bugs and runs |
| Collaboration | Discussion on requirements, gaps, test cases, bugs and scripts; @mentions limited to project members; one reviewer per artifact; inbox for mentions, review requests and comments on what you review; "Assigned to me" on the dashboard |
| GitHub | Connect a repository with a fine-grained token (checked for push rights, stored encrypted, never returned). An approved script becomes a one-commit pull request with the suite, the runner files and a GitHub Actions workflow |
| CI results | Project CI tokens (hash stored, shown once, revocable). `POST /ci/runs` accepts only those tokens and records CI runs with results, commit and a link to the GitHub run |

## Verification

- Backend: 117 tests. 116 pass here with the Podman runner image present; the OCR test is skipped without Tesseract
  (it runs in CI). The 6 new Phase 5 tests cover the traceability matrix and outdated detection, impact analysis
  with connected modules and every decision type (including dropped AI items and never-overwrite), analytics and
  filters, comments, mentions, permissions, reviewers and the inbox, the GitHub pull request contents (workflow,
  runner files, secret names) with token encryption, and CI reporting with JWT rejection and token revocation. The
  OpenAPI-driven isolation suite covers every new project route.
- Frontend: strict TypeScript, ESLint, 21 unit tests.
- End to end: 10 Playwright tests. The new one links a test case to a requirement, sees it covered in Traceability,
  edits the requirement, sees the test case marked outdated, runs an impact analysis and keeps the case, comments
  on the test case and opens the report.
- Not verified: a real model, and a real GitHub repository and Actions run (no token was available; the GitHub
  calls are tested with a fake client).

## Limits and deviations

- Traceability is computed per request in Python (marked as a shortcut): fine to a few thousand artifacts per
  project; move to SQL JSONB queries with GIN indexes or a materialised link table beyond that.
- Inbox items open the right project tab, not the exact dialog.
- No email notifications (in-app only, as decided). No GitHub issues for bugs.
- CI runs carry results but not screenshots or traces; those stay as the workflow's GitHub artifact.

## Next: Phase 6

Production readiness: security review, performance, Docker deployment, CI/CD, monitoring, documentation, backup and
recovery.
