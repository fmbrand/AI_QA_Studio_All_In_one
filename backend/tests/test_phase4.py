"""Phase 4: environments, script safety, scripts and versions, sandbox runs, failure analysis, explore agent."""

import io
import json
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_engine.llm.fake import ScriptedProvider
from app.integrations import sandbox
from app.integrations.sandbox import ContainerSandbox, SandboxResult
from app.models import ExploreAction, ExploreSession, Job, TestEnvironment
from app.services import ai_runtime, explore, script_safety
from app.worker.runner import run_pending
from tests.conftest import Api, add_member, register
from tests.files import make_png

SECRET = "s3cr3t-Passw0rd!"
SPEC = """import { test, expect } from "@studio/base";
import { LoginPage } from "../pages/LoginPage";

test("TC_001 Verify that a registered user can sign in", async ({ page }) => {
  const login = new LoginPage(page);
  await login.open();
  await login.signIn(process.env.E2E_USERNAME!, process.env.E2E_PASSWORD!);
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
});
"""
PAGE = """import type { Page, Locator } from "@playwright/test";

export class LoginPage {
  readonly email: Locator;
  constructor(private readonly page: Page) {
    this.email = page.getByLabel("Email");
  }
  async open() { await this.page.goto("/login"); }
  async signIn(user: string, pass: string) {
    await this.email.fill(user);
    await this.page.getByLabel("Password").fill(pass);
    await this.page.getByRole("button", { name: "Sign in" }).click();
  }
}
"""
GOOD = [{"path": "tests/login.spec.ts", "content": SPEC}, {"path": "pages/LoginPage.ts", "content": PAGE}]


def rules(files: list[dict[str, str]]) -> set[str]:
    return {str(v["rule"]) for v in script_safety.check(files)}


# ---- safety check (no database) -----------------------------------------------------------------


def test_safety_accepts_the_contract_and_rejects_escapes() -> None:
    assert script_safety.check(GOOD) == []
    assert script_safety.covered_keys(GOOD) == {"TC_001"}
    bad = {
        "no_require": 'const cp = require("child_process");',
        "bad_import": 'import { execSync } from "child_process";',
        "unguarded_test": 'import { test } from "@playwright/test";',
        "no_process": "process.exit(1);",
        "no_fetch": 'await fetch("https://evil.example");',
        "no_routing": 'await page.route("**/*", r => r.continue());',
        "no_new_browser": "const ctx = await browser.newContext();",
        "no_eval": 'eval("1+1");',
        "no_fixture_override": "export const t = test.extend({ request: async ({}, use) => use(null) });",
    }
    for rule, line in bad.items():
        files = [{"path": "tests/x.spec.ts", "content": 'import { test } from "@studio/base";\n' + line}]
        assert rule in rules(files), rule
    assert "no_process" not in rules(
        [
            {
                "path": "tests/x.spec.ts",
                "content": 'import { test } from "@studio/base";\n'
                "const u = process.env.E2E_USER; // process.exit() in a comment is fine",
            }
        ]
    )
    assert "no_process" in rules(
        [{"path": "tests/x.spec.ts", "content": 'import { test } from "@studio/base";\nprocess.env.DATABASE_URL'}]
    )
    assert "bad_path" in rules([*GOOD, {"path": "../etc/passwd.ts", "content": ""}])
    assert "bad_import" in rules([*GOOD, {"path": "pages/A.ts", "content": 'import x from "../../secrets";'}])
    assert "no_tests" in rules([{"path": "pages/A.ts", "content": ""}])


# ---- helpers ------------------------------------------------------------------------------------


def approved_case(api: Api, pid: str, title: str = "Verify that a registered user can sign in") -> dict[str, Any]:
    base = f"/api/v1/projects/{pid}/test-cases"
    tc = api.post(
        base,
        json={
            "title": title,
            "expected_result": "The dashboard is shown.",
            "steps": ["Open /login", "Enter valid credentials", "Press Sign in"],
        },
    ).json()["data"]
    api.post(f"{base}/{tc['id']}/approve", headers={"If-Match": '"1"'})
    return tc


def environment(api: Api, pid: str, authorize: bool = True) -> dict[str, Any]:
    env = api.post(
        f"/api/v1/projects/{pid}/environments",
        json={
            "name": "Staging",
            "base_url": "https://staging.example.test",
            "allowed_hosts": ["cdn.example.test"],
            "secrets": {"E2E_USERNAME": "qa@example.test", "E2E_PASSWORD": SECRET},
        },
    ).json()["data"]
    if authorize:
        env = api.post(
            f"/api/v1/projects/{pid}/environments/{env['id']}/authorize",
            json={"authorized": True},
            headers={"If-Match": f'"{env["version"]}"'},
        ).json()["data"]
    return env


def approved_script(api: Api, pid: str, case_id: str) -> dict[str, Any]:
    sc = api.post(
        f"/api/v1/projects/{pid}/automation/scripts", json={"name": "Login", "test_case_ids": [case_id], "files": GOOD}
    ).json()["data"]
    return api.post(
        f"/api/v1/projects/{pid}/automation/scripts/{sc['id']}/approve", headers={"If-Match": '"1"'}
    ).json()["data"]


# ---- environments -------------------------------------------------------------------------------


def test_environments_keep_secrets_and_authorization_with_admins(
    owner: Api, project: dict[str, Any], client: TestClient, session_factory: Any
) -> None:
    pid = project["id"]
    engineer = register(client, "eng@example.com")
    add_member(owner, pid, engineer, "qa_engineer")
    base = f"/api/v1/projects/{pid}/environments"
    assert engineer.post(base, json={"name": "X", "base_url": "https://x.example.test"}).status_code == 403
    assert (
        owner.post(base, json={"name": "X", "base_url": "https://u:p@x.example.test"}).json()["code"] == "invalid_url"
    )
    bad_secret = owner.post(
        base, json={"name": "X", "base_url": "https://x.example.test", "secrets": {"PASSWORD": "a"}}
    )
    assert bad_secret.json()["code"] == "invalid_secret_name"
    env = environment(owner, pid)
    assert env["authorized"] and env["secret_names"] == ["E2E_PASSWORD", "E2E_USERNAME"]
    listing = engineer.get(base).text
    assert SECRET not in listing and "qa@example.test" not in listing
    with session_factory() as db:
        stored = db.execute(select(TestEnvironment.secrets_encrypted)).scalar_one()
        assert SECRET not in stored
    moved = owner.patch(
        f"{base}/{env['id']}",
        json={"base_url": "https://prod.example.test"},
        headers={"If-Match": f'"{env["version"]}"'},
    ).json()["data"]
    assert moved["authorized"] is False, "pointing an environment elsewhere revokes its authorization"


# ---- scripts ------------------------------------------------------------------------------------


def test_scripts_need_approved_cases_safe_code_and_versioned_review(owner: Api, project: dict[str, Any]) -> None:
    pid = project["id"]
    base = f"/api/v1/projects/{pid}/automation/scripts"
    tc = approved_case(owner, pid)
    draft = owner.post(
        f"/api/v1/projects/{pid}/test-cases", json={"title": "Verify that drafts are rejected", "expected_result": "x"}
    ).json()["data"]
    refused = owner.post(base, json={"name": "x", "test_case_ids": [draft["id"]], "files": GOOD})
    assert refused.json()["code"] == "test_case_not_approved"
    unsafe = [GOOD[0] | {"content": SPEC + '\nimport { execSync } from "child_process";\n'}, GOOD[1]]
    sc = owner.post(base, json={"name": "Login", "test_case_ids": [tc["id"]], "files": unsafe}).json()["data"]
    assert sc["key"] == "AUTO-001" and sc["violation_count"] == 1 and sc["uncovered"] == []
    blocked = owner.post(f"{base}/{sc['id']}/approve", headers={"If-Match": '"1"'})
    assert blocked.status_code == 409 and blocked.json()["code"] == "script_unsafe"
    fixed = owner.patch(
        f"{base}/{sc['id']}", json={"files": GOOD, "change_reason": "remove child_process"}, headers={"If-Match": '"1"'}
    ).json()["data"]
    assert fixed["current_version_no"] == 2 and fixed["current"]["violations"] == []
    approved = owner.post(f"{base}/{sc['id']}/approve", headers={"If-Match": '"2"'}).json()["data"]
    assert approved["status"] == "approved" and approved["approved_version_no"] == 2
    renamed_test = [GOOD[0] | {"content": SPEC.replace("TC_001 ", "")}, GOOD[1]]
    edited = owner.patch(f"{base}/{sc['id']}", json={"files": renamed_test}, headers={"If-Match": '"2"'}).json()["data"]
    assert edited["status"] == "draft" and edited["approved_version_no"] == 2, "the approved version is kept"
    assert edited["uncovered"] == ["TC_001"], "a test case without a test titled with its key is reported"
    archive = zipfile.ZipFile(io.BytesIO(owner.get(f"{base}/{sc['id']}/download").content))
    assert sorted(archive.namelist()) == ["pages/LoginPage.ts", "tests/login.spec.ts"]


def test_generation_uses_approved_cases_and_never_sends_secret_values(
    owner: Api, project: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    tc = approved_case(owner, pid)
    env = environment(owner, pid)
    body = {"test_case_ids": [tc["id"]], "environment_id": env["id"]}
    assert owner.post(f"/api/v1/projects/{pid}/automation/generate", json=body).json()["code"] == "ai_not_configured"
    provider = ScriptedProvider(
        [
            {
                "files": GOOD,
                "test_map": [{"test_case_key": "TC_001", "test_title": "TC_001 x"}],
                "assumptions": ["The heading text 'Dashboard' is a guess"],
            }
        ]
    )
    ai_runtime.set_llm_provider(provider)
    job = owner.post(f"/api/v1/projects/{pid}/automation/generate", json=body).json()["data"]
    run_pending(session_factory)
    result = owner.get(f"/api/v1/jobs/{job['id']}").json()["data"]["result"]
    assert result["violations"] == 0 and result["uncovered"] == []
    sent = provider.requests[0].user
    assert "Verify that a registered user can sign in" in sent and "E2E_PASSWORD" in sent
    assert SECRET not in sent and "qa@example.test" not in sent, "secret values never reach the model"
    sc = owner.get(f"/api/v1/projects/{pid}/automation/scripts/{result['script_id']}").json()["data"]
    assert sc["status"] == "draft" and sc["current"]["origin"] == "ai"
    assert sc["current"]["assumptions"] == ["The heading text 'Dashboard' is a guess"]


# ---- runs ---------------------------------------------------------------------------------------


FAILURE_MESSAGE = (
    "\x1b[31mError: expect(locator).toBeVisible() failed\x1b[39m\n"
    f"Locator: getByRole('heading', {{ name: 'Dashboard' }})\npassword {SECRET}"
)


class FakeSandbox:
    """Writes the report and artifacts a real Playwright run would leave behind."""

    def __init__(self) -> None:
        self.env: dict[str, str] = {}
        self.files: list[str] = []

    def run_tests(self, workdir: Path, env: dict[str, str], timeout: int) -> SandboxResult:
        self.env = env
        self.files = sorted(str(p.relative_to(workdir).as_posix()) for p in workdir.rglob("*.ts"))
        art = workdir / "results" / "artifacts" / "login-TC-001"
        art.mkdir(parents=True)
        (art / "test-failed-1.png").write_bytes(make_png("fail"))
        (art / "error-context.md").write_text('- heading "Welcome back" [level=1]\n- button "Sign in"\n')
        report = {
            "suites": [
                {
                    "title": "login.spec.ts",
                    "file": "login.spec.ts",
                    "specs": [
                        {
                            "title": "TC_001 Verify that a registered user can sign in",
                            "file": "login.spec.ts",
                            "tests": [
                                {
                                    "status": "unexpected",
                                    "results": [
                                        {
                                            "status": "failed",
                                            "duration": 1532,
                                            "errors": [
                                                {
                                                    "message": FAILURE_MESSAGE,
                                                    "stack": "at tests/login.spec.ts:8:3",
                                                }
                                            ],
                                            "attachments": [
                                                {
                                                    "name": "screenshot",
                                                    "contentType": "image/png",
                                                    "path": "/tmp/pw-artifacts/login-TC-001/test-failed-1.png",
                                                },
                                                {
                                                    "name": "error-context",
                                                    "contentType": "text/markdown",
                                                    "path": "/tmp/pw-artifacts/login-TC-001/error-context.md",
                                                },
                                                {
                                                    "name": "escape",
                                                    "contentType": "image/png",
                                                    "path": "/tmp/pw-artifacts/../../etc/passwd.png",
                                                },
                                            ],
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ]
        }
        (workdir / "results" / "report.json").write_text(json.dumps(report))
        return SandboxResult(exit_code=1, output=f"1 failed\nlogging in with {SECRET}", timed_out=False)

    def mcp_command(self, env: dict[str, str], mcp_args: list[str]) -> tuple[list[str], dict[str, str]]:
        raise AssertionError("not used")


def failed_run(owner: Api, pid: str, session_factory: Any) -> tuple[dict[str, Any], FakeSandbox]:
    tc = approved_case(owner, pid)
    env = environment(owner, pid)
    sc = approved_script(owner, pid, tc["id"])
    fake = FakeSandbox()
    sandbox.set_sandbox(fake)
    run = owner.post(
        f"/api/v1/projects/{pid}/automation/execute", json={"script_id": sc["id"], "environment_id": env["id"]}
    ).json()["data"]
    run_pending(session_factory)
    return owner.get(f"/api/v1/projects/{pid}/automation/runs/{run['id']}").json()["data"], fake


def test_runs_need_a_sandbox_an_approved_script_and_an_authorized_environment(
    owner: Api, project: dict[str, Any]
) -> None:
    pid = project["id"]
    tc = approved_case(owner, pid)
    env = environment(owner, pid, authorize=False)
    url = f"/api/v1/projects/{pid}/automation/execute"
    draft = owner.post(
        f"/api/v1/projects/{pid}/automation/scripts", json={"name": "x", "test_case_ids": [tc["id"]], "files": GOOD}
    ).json()["data"]
    body = {"script_id": draft["id"], "environment_id": env["id"]}
    assert owner.post(url, json=body).json()["code"] == "sandbox_not_configured"
    assert owner.get("/api/v1/ai/status").json()["data"]["sandbox"]["configured"] is False
    sandbox.set_sandbox(FakeSandbox())
    assert owner.get("/api/v1/ai/status").json()["data"]["sandbox"]["configured"] is True
    assert owner.post(url, json=body).json()["code"] == "script_not_approved"
    owner.post(f"/api/v1/projects/{pid}/automation/scripts/{draft['id']}/approve", headers={"If-Match": '"1"'})
    assert owner.post(url, json=body).json()["code"] == "environment_not_authorized"


def test_a_run_stores_results_artifacts_and_a_report_without_leaking_secrets(
    owner: Api, project: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    run, fake = failed_run(owner, pid, session_factory)
    assert run["key"] == "RUN-001" and run["status"] == "failed" and run["totals"]["failed"] == 1
    assert fake.files == ["pages/LoginPage.ts", "tests/login.spec.ts"], "only the approved version's files run"
    assert fake.env["E2E_BASE_URL"] == "https://staging.example.test" and fake.env["E2E_PASSWORD"] == SECRET
    assert fake.env["E2E_ALLOWED_HOSTS"] == "cdn.example.test,staging.example.test"
    r = run["results"][0]
    assert r["test_case_key"] == "TC_001" and r["status"] == "failed" and r["duration_ms"] == 1532
    assert "\x1b" not in r["error_message"], "colour codes are stripped"
    assert SECRET not in json.dumps(run), "secret values are redacted from errors and the log"
    assert sorted(a["kind"] for a in r["artifacts"]) == ["error-context", "screenshot"], "paths outside are ignored"
    shot = next(a for a in r["artifacts"] if a["kind"] == "screenshot")
    url = owner.get(f"/api/v1/projects/{pid}/automation/results/{r['id']}/artifacts/{shot['id']}/url").json()
    assert owner.client.get(url["data"]["url"]).content.startswith(b"\x89PNG")
    totals = owner.get("/api/v1/dashboard").json()["data"]["totals"]
    assert (totals["automation_runs"], totals["failed_runs"], totals["approved_test_cases"]) == (1, 1, 1)
    md = owner.get(f"/api/v1/projects/{pid}/automation/runs/{run['id']}/report").text
    assert md.startswith("# Execution report RUN-001") and "| TC_001 Verify that" in md and SECRET not in md


def test_failure_analysis_keeps_only_quoted_evidence_and_a_failure_becomes_a_draft_bug(
    owner: Api, project: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    run, _ = failed_run(owner, pid, session_factory)
    r = run["results"][0]
    analysis = {
        "category": "locator",
        "summary": "The heading is called 'Welcome back', not 'Dashboard'",
        "explanation": "The page shows a different heading.",
        "evidence": [
            {"source": "snapshot", "quote": 'heading "Welcome back"'},
            {"source": "error", "quote": "TimeoutError: page crashed"},
        ],
        "suggested_fix": "Assert on the real heading or wait for navigation.",
        "code_change": None,
        "locator_suggestions": [],
        "likely_app_bug": False,
        "confidence": "medium",
    }
    unsupported = analysis | {
        "evidence": [{"source": "code", "quote": "this line is not in the code"}],
        "likely_app_bug": True,
        "confidence": "high",
    }
    provider = ScriptedProvider([analysis, unsupported])
    ai_runtime.set_llm_provider(provider)
    url = f"/api/v1/projects/{pid}/automation/results/{r['id']}"
    owner.post(f"{url}/analyze")
    run_pending(session_factory)
    assert provider.requests[0].images, "the failure screenshot is sent to the model"
    assert 'heading "Welcome back"' in provider.requests[0].user, "the page snapshot is sent too"
    got = owner.get(f"/api/v1/projects/{pid}/automation/runs/{run['id']}").json()["data"]["results"][0]["analysis"]
    assert got["category"] == "locator" and got["dropped_evidence"] == 1 and len(got["evidence"]) == 1
    owner.post(f"{url}/analyze")
    run_pending(session_factory)
    got = owner.get(f"/api/v1/projects/{pid}/automation/runs/{run['id']}").json()["data"]["results"][0]["analysis"]
    assert (got["category"], got["likely_app_bug"], got["confidence"]) == ("unknown", False, "low")

    bug = owner.post(f"{url}/bug").json()["data"]
    assert bug["status"] == "draft" and bug["key"] == "BUG-001" and bug["title"].startswith("TC_001 fails")
    assert [s["text"] for s in bug["steps"]] == ["Open /login", "Enter valid credentials", "Press Sign in"]
    assert {"severity", "priority", "actual_result"} <= set(bug["needs_confirmation"])
    assert [a["filename"] for a in bug["attachments"]] == ["test-failed-1.png"]
    assert owner.post(f"{url}/bug").json()["code"] == "bug_exists"


# ---- explore agent ------------------------------------------------------------------------------


class FakeBrowser:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def list_tools(self) -> list[dict[str, Any]]:
        names = ["browser_navigate", "browser_snapshot", "browser_click", "browser_type", "browser_evaluate"]
        return [{"name": n, "description": n, "inputSchema": {"type": "object"}} for n in names]

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, arguments))
        text = f'### Snapshot\n- textbox "Password" [ref=e16]\n- typed {arguments.get("text", "")}'
        return {"content": [{"type": "text", "text": text}]}


def step(tool: str | None, args: dict[str, Any] | None = None, done: bool = False) -> dict[str, Any]:
    return {
        "done": done,
        "summary": "Login page has email, password and a Sign in button",
        "action": {"tool": tool, "arguments_json": json.dumps(args or {}), "reason": "next"} if tool else None,
        "findings": [
            {
                "page": "/login",
                "element": "Sign in button",
                "locator": "page.getByRole('button', { name: 'Sign in' })",
                "note": "",
            }
        ],
    }


def test_explore_agent_allowlists_tools_asks_approval_and_hides_credentials(
    owner: Api, project: dict[str, Any], session_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = project["id"]
    env = environment(owner, pid)
    sandbox.set_sandbox(FakeSandbox())
    assert (
        owner.post(
            f"/api/v1/projects/{pid}/automation/explore",
            json={"environment_id": env["id"], "goal": "Learn the login page"},
        ).json()["code"]
        == "ai_not_configured"
    )
    ai_runtime.set_llm_provider(
        ScriptedProvider(
            [
                step("browser_evaluate", {"function": "() => document.cookie"}),
                step("browser_navigate", {"url": "https://evil.example/"}),
                step("browser_type", {"element": "Password", "target": "e16", "text": "{{E2E_PASSWORD}}"}),
                step("browser_click", {"element": "Sign in", "target": "e17"}),
                step(None, done=True),
            ]
        )
    )
    sess = owner.post(
        f"/api/v1/projects/{pid}/automation/explore",
        json={"environment_id": env["id"], "start_path": "/login", "goal": "Learn the login page"},
    ).json()["data"]
    asked: list[str] = []
    decisions = iter(["approved", "rejected"])

    def decide(db: Any, action: ExploreAction, s: ExploreSession, timeout: int) -> str:
        asked.append(f"{action.tool}:{action.status}:{s.status}")
        action.status = next(decisions)
        return action.status

    monkeypatch.setattr(explore, "_wait_for_decision", decide)
    browser = FakeBrowser()
    with session_factory() as db:
        job = db.get(Job, sess["job_id"])
        row = db.get(ExploreSession, sess["id"])
        result = explore.run_agent(
            db, row, browser, job, lambda *a: None, {"E2E_PASSWORD": SECRET}, "https://staging.example.test"
        )
        db.commit()
    assert result["findings"] == 1
    assert asked == ["browser_type:pending:awaiting_approval", "browser_click:pending:awaiting_approval"]
    assert [c[0] for c in browser.calls] == ["browser_navigate", "browser_type"], "refused and blocked steps never run"
    assert browser.calls[1][1]["text"] == SECRET, "the placeholder is filled in only on the way to the browser"
    detail = owner.get(f"/api/v1/projects/{pid}/automation/explore/{sess['id']}").json()["data"]
    assert [(a["tool"], a["status"]) for a in detail["actions"]] == [
        ("browser_navigate", "executed"),
        ("browser_evaluate", "blocked"),
        ("browser_navigate", "blocked"),
        ("browser_type", "executed"),
        ("browser_click", "rejected"),
    ]
    assert detail["status"] == "completed" and SECRET not in json.dumps(detail)
    assert detail["actions"][3]["arguments"]["text"] == "{{E2E_PASSWORD}}"
    assert detail["actions"][3]["needs_approval"]


# ---- the real sandbox (runs where Podman or Docker and the runner image are available) ----------


def _engine() -> str | None:
    for engine in ("podman", "docker"):
        if shutil.which(engine):
            probe = subprocess.run(
                [engine, "image", "exists" if engine == "podman" else "inspect", "aiqa-playwright-runner:1.65.1"],
                capture_output=True,
            )
            if probe.returncode == 0:
                return engine
    return None


@pytest.mark.skipif(_engine() is None, reason="no container engine with the runner image")
def test_real_sandbox_runs_a_suite_and_blocks_other_hosts(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "real.spec.ts").write_text("""import { test, expect } from "@studio/base";
test("TC_001 passes", async ({ page }) => {
  await page.setContent("<h1>Hello</h1>");
  await expect(page.getByRole("heading", { name: "Hello" })).toBeVisible();
});
test("TC_002 other hosts are blocked", async ({ request }) => {
  await expect(request.get("https://example.com/")).rejects.toThrow(/Blocked request/);
  expect(process.env.E2E_SECRET_CHECK).toBe("visible-inside-only");
  expect(1).toBe(2);
});
""")
    engine = _engine()
    assert engine
    box = ContainerSandbox(engine, "aiqa-playwright-runner:1.65.1", "2g", "2")
    result = box.run_tests(
        tmp_path,
        {
            "E2E_BASE_URL": "http://app.invalid",
            "E2E_ALLOWED_HOSTS": "app.invalid",
            "E2E_SECRET_CHECK": "visible-inside-only",
        },
        300,
    )
    from app.services.runs import parse_report

    rows = parse_report(json.loads((tmp_path / "results" / "report.json").read_text(encoding="utf-8")))
    assert [(r["title"], r["status"]) for r in rows] == [
        ("TC_001 passes", "passed"),
        ("TC_002 other hosts are blocked", "failed"),
    ]
    assert "real.spec.ts:9:13" in rows[1]["error_message"], "only the deliberate assertion failed"
    assert any(a["name"] == "trace" for a in rows[1]["attachments"]), "failed tests keep their trace"
    assert (tmp_path / "results" / "artifacts").is_dir() and result.exit_code == 1
