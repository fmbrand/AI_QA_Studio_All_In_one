<div align="center">

# 🧪 AI QA Studio

**An AI-assisted QA workspace that turns requirements, designs and documents into reviewed gaps, test cases, bug
reports and sandboxed Playwright automation, with full traceability.**

[![CI](https://github.com/fmbrand/AI_QA_Studio_All_In_one/actions/workflows/ci.yml/badge.svg)](https://github.com/fmbrand/AI_QA_Studio_All_In_one/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-2EAD33?logo=playwright&logoColor=white)
![Claude](https://img.shields.io/badge/Claude-MCP%20connector-D97757?logo=anthropic&logoColor=white)

[Features](#-features) · [Tour](#-tour) · [How the AI stays honest](#%EF%B8%8F-how-the-ai-stays-honest) ·
[Architecture](#%EF%B8%8F-architecture) · [Quick start](#-quick-start) · [Docs](#-documentation)

<img src="docs/images/traceability.png" alt="Traceability matrix: every requirement with its gaps, test cases, bugs and automation runs" width="100%" />

</div>

## 💡 Why

QA teams spend most of their time reading requirements, spotting what is missing, writing test cases and keeping
them in sync when the product changes. AI can speed that up, but only if its output is **grounded in the real
project documents** and **always reviewed by a person**. AI QA Studio is built around that idea: each project has
its own knowledge base, every AI result cites its source, nothing becomes official without a reviewer, and every
change is traceable from requirement to automated run.

## ✨ Features

| | |
| --- | --- |
| 📁 **Project workspaces** | Projects with members and roles (owner, admin, QA engineer, viewer), modules and connected modules, strict isolation between projects |
| 📄 **Context engine** | PDF, Word, Excel and image uploads with versioning and OCR; hybrid semantic + keyword search with pgvector |
| 📋 **Requirement analysis** | Requirements with stable `REQ-###` keys, versions and review; AI extraction where every requirement quotes its source |
| 🎨 **Figma analyzer** | Import Figma frames (encrypted per-project token) or screenshots; AI lists components, states and missing information |
| 🔍 **Gap analysis** | Finds missing, conflicting and unclear requirements, each with quoted evidence, priority and confidence |
| ✅ **Test case generator** | `TC_###` cases with "Verify that…" titles, steps, types and priorities; versions, duplicate detection, XLSX/CSV/PDF export |
| 🐞 **Bug report generator** | Structured bug reports from a title and evidence; anything not reported is marked *needs confirmation*, never invented |
| 🤖 **Automation center** | Playwright + TypeScript page-object scripts, a static safety check, and runs in a throwaway Podman/Docker sandbox with screenshots and traces |
| 🧭 **Explore agent** | AI drives a sandboxed browser through Playwright MCP with a tool allowlist, a full action log and approval for sensitive steps |
| 🔗 **Traceability and impact** | Requirement → design → gap → test case → bug → script → run; outdated tests are flagged and change impact is reviewable |
| 📊 **QA reports** | Coverage, pass rate, executions per day, bugs by severity and gaps by priority, with table views |
| 👥 **Collaboration** | Comments, @mentions, a reviewer per artifact and an in-app inbox |
| 🔄 **GitHub and CI** | Approved suites become a pull request with a GitHub Actions workflow that reports results back |
| 🧠 **Bring your own model** | Claude, OpenAI(-compatible) or local Ollama; set by a super admin in the UI, or a personal Claude key per user |
| 🔌 **Claude Pro/Max connector** | An MCP server so each user's own Claude Desktop or Claude Code (no API key) can read their projects and save draft test cases |

## 📸 Tour

> Screenshots use a fully synthetic demo project, *ServiceHub — Home Services Marketplace*.

<table>
  <tr>
    <td width="50%"><b>Dashboard</b><br/>Everything across your projects, plus activity and background jobs.<br/><img src="docs/images/dashboard.png" alt="Dashboard" /></td>
    <td width="50%"><b>Requirements</b><br/>Versioned requirements with keys, types, priorities and review status.<br/><img src="docs/images/requirements.png" alt="Requirements" /></td>
  </tr>
  <tr>
    <td><b>Gap analysis</b><br/>Missing states, conflicting rules and edge cases, triaged by priority.<br/><img src="docs/images/gap-analysis.png" alt="Gap analysis" /></td>
    <td><b>Every gap shows its evidence</b><br/>The exact requirement text the finding is based on.<br/><img src="docs/images/gap-detail.png" alt="Gap detail with evidence" /></td>
  </tr>
  <tr>
    <td><b>Test cases</b><br/>Generated or written by hand, reviewed, exported in the team's format.<br/><img src="docs/images/test-cases.png" alt="Test cases" /></td>
    <td><b>Sources, review and discussion</b><br/>AI confidence, cited requirement, reviewer and @mentions on every case.<br/><img src="docs/images/test-case-detail.png" alt="Test case detail with discussion" /></td>
  </tr>
  <tr>
    <td><b>Bug reports</b><br/>Severity and priority, with unconfirmed fields flagged instead of guessed.<br/><img src="docs/images/bug-reports.png" alt="Bug reports" /></td>
    <td><b>QA reports</b><br/>Coverage, pass rate and trends from stored data, filterable by module and date.<br/><img src="docs/images/qa-reports.png" alt="QA reports" /></td>
  </tr>
  <tr>
    <td><b>Automation runs</b><br/>Approved Playwright suites run in an isolated container.<br/><img src="docs/images/automation.png" alt="Automation runs" /></td>
    <td><b>Failure details</b><br/>Assertion, call log, screenshot and trace, then AI failure analysis or a draft bug in one click.<br/><img src="docs/images/run-detail.png" alt="Failed run detail" /></td>
  </tr>
  <tr>
    <td colspan="2"><b>Connect Claude (Pro / Max, no API key)</b><br/>Each user copies a one-time setup into Claude Desktop or Claude Code and works on their projects from their own Claude plan.<br/><img src="docs/images/connect-claude.png" alt="Connect Claude settings" width="70%" /></td>
  </tr>
</table>

## 🛡️ How the AI stays honest

- **Grounded or dropped.** Every requirement, gap, test case and bug cause must quote its source. Results whose quote
  is not found in the project's documents are discarded, not saved.
- **Schema-validated.** Every model answer is validated against a strict schema, with one repair attempt; invalid
  output is never stored partially.
- **Humans approve.** AI output starts as *draft* or *open*. Approved work is never overwritten: edits create a new
  version that goes back to review.
- **Nothing invented in bug reports.** Steps, environment and results the reporter did not give are marked *needs
  confirmation*.
- **Untrusted code stays in the sandbox.** Generated scripts pass a static safety check and run only in a
  locked-down container (no capabilities, read-only filesystem, memory and process limits, host allowlist).
- **Secrets stay secret.** Figma, GitHub and model keys are encrypted at rest and never returned by the API.
- **Every call is logged** with its prompt version, model, tokens and latency.

## 🏗️ Architecture

```mermaid
flowchart LR
    U([QA team]) --> W[Next.js web app]
    C([Claude Desktop / Claude Code<br/>user's Pro or Max plan]) -- MCP --> A
    W -- REST + JWT --> A[FastAPI API]
    A --> DB[(PostgreSQL<br/>+ pgvector)]
    A --> Q[[Job queue]]
    Q --> K[Worker]
    K --> AI{{AI layer<br/>Claude · OpenAI · Ollama}}
    K --> E[Embeddings + OCR]
    K --> S[Podman / Docker sandbox<br/>Playwright runner]
    A -- pull requests --> G[GitHub]
    G -- Actions results via CI token --> A
```

| Layer | Stack |
| --- | --- |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, TanStack Query |
| Backend | Python 3.12+, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 16+ with pgvector; PostgreSQL-backed job queue and worker |
| AI | Provider-independent layer (Anthropic SDK for Claude, OpenAI SDK for OpenAI-compatible servers and Ollama), local fastembed embeddings, Tesseract OCR |
| Automation | Playwright + TypeScript in a Podman/Docker sandbox; Playwright MCP for the explore agent |
| Integrations | Figma, GitHub (pull requests and Actions), MCP server for Claude apps |
| Quality | 121 backend tests (pytest, real PostgreSQL), 21 frontend unit tests (Vitest), 10 end-to-end tests (Playwright), AI golden-set evals, CI on every push |

## 🚀 Quick start

### Docker Compose

```bash
cp .env.example .env          # set JWT_SECRET to a long random string
docker compose up --build
```

Web app: http://localhost:3000 · API docs: http://localhost:8000/api/docs

### Local development

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 22+, PostgreSQL 16+ with pgvector. Optional:
Tesseract (OCR), Podman or Docker (automation sandbox), a model (Claude/OpenAI key or Ollama).

```bash
# Backend (terminal 1)
cd backend
cp .env.example .env
uv sync
python scripts/devdb.py start        # throwaway PostgreSQL on 127.0.0.1:5434
uv run alembic upgrade head
uv run python scripts/seed.py         # optional demo user + project (prints the password)
uv run uvicorn app.main:app --reload --port 8000

# Worker (terminal 2)
cd backend && uv run python -m app.worker

# Frontend (terminal 3)
cd frontend
cp .env.example .env.local
npm install
npm run dev                           # http://localhost:3000
```

Turn on AI from the UI: make yourself a super admin once with
`uv run python scripts/superadmin.py you@example.com`, then open **Settings › AI model**. Users can also add their
own Claude key, or connect their Claude Pro/Max app under **Settings › Connect Claude**. Everything else works
without a model.

Full instructions (Windows notes, sandbox image, GitHub, environment variables): [docs/setup-guide.md](docs/setup-guide.md).

## 🧪 Tests

```bash
cd backend && uv run pytest           # 121 tests against a real PostgreSQL
cd frontend && npm test               # 21 unit and component tests
cd frontend && npm run e2e            # 10 Playwright tests against the running stack
cd backend && uv run python scripts/run_evals.py   # AI golden set; needs a model, costs tokens
```

CI runs lint, formatting, type checks, a migration drift check, all three suites and both Docker builds on every
push and pull request.

## 📂 Repository layout

```
backend/      FastAPI app (app/), AI engine (ai_engine/), Alembic migrations, worker, evals, scripts, tests
frontend/     Next.js app (app/), components, lib (API client, queries), tests (unit, e2e)
automation/   Playwright runner image used by the sandbox and pushed with GitHub suites
docs/         architecture, database schema, API, setup and user guides, phase summaries, images
.github/      CI and AI eval workflows
```

## 📚 Documentation

- [Architecture](docs/architecture.md) · [Database schema](docs/database-schema.md) · [API](docs/api-documentation.md)
- [Setup guide](docs/setup-guide.md) · [User guide](docs/user-guide.md)
- Phase summaries: [1](docs/phase-1-summary.md) · [2](docs/phase-2-summary.md) · [3](docs/phase-3-summary.md) ·
  [4](docs/phase-4-summary.md) · [5](docs/phase-5-summary.md)

## 🗺️ Roadmap

- [x] Phase 1: foundation (auth, projects, roles, modules, documents, jobs, activity)
- [x] Phase 2: context engine and requirement analysis
- [x] Phase 3: Figma analyzer, gap analysis, test case and bug report generators
- [x] Phase 4: Playwright automation in a sandbox, failure analysis, MCP explore agent
- [x] Phase 5: traceability, impact analysis, reports, collaboration, GitHub and CI
- [x] Model settings in the UI, personal Claude keys, Claude Pro/Max connector (MCP)
- [ ] Phase 6: production readiness (security review, performance, deployment, monitoring, backup and recovery)

## 👤 Author

**Faizul Islam Fahim**, Software Quality Assurance Engineer
[GitHub](https://github.com/fmbrand) · [LinkedIn](https://www.linkedin.com/in/faizul-islam-fahim/)

If this project is useful to you, a ⭐ helps others find it.
