"""Phase 5: traceability, change impact, analytics, collaboration, GitHub pull requests and CI results."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from ai_engine.llm.fake import ScriptedProvider
from app.integrations import github as gh
from app.models import GitHubConnection
from app.services import ai_runtime
from app.worker.runner import run_pending
from tests.conftest import Api, add_member, register
from tests.test_phase4 import GOOD, approved_script

REPORT = {
    "suites": [
        {
            "title": "login.spec.ts",
            "specs": [
                {
                    "title": "TC_001 Verify that a registered user can sign in",
                    "file": "login.spec.ts",
                    "tests": [{"status": "expected", "results": [{"status": "passed", "duration": 900}]}],
                },
                {
                    "title": "TC_009 Verify that something else works",
                    "file": "login.spec.ts",
                    "tests": [
                        {
                            "status": "unexpected",
                            "results": [{"status": "failed", "duration": 400, "errors": [{"message": "boom"}]}],
                        }
                    ],
                },
            ],
        }
    ]
}


def requirement(api: Api, pid: str, title: str, module_id: str | None = None) -> dict[str, Any]:
    base = f"/api/v1/projects/{pid}/requirements"
    r = api.post(
        base, json={"type": "functional", "title": title, "module_id": module_id, "description": f"{title}."}
    ).json()["data"]
    return api.post(f"{base}/{r['id']}/approve", headers={"If-Match": '"1"'}).json()["data"]


def case(api: Api, pid: str, title: str, requirement_ids: list[str], approve: bool = True) -> dict[str, Any]:
    base = f"/api/v1/projects/{pid}/test-cases"
    tc = api.post(
        base, json={"title": title, "expected_result": "It works.", "requirement_ids": requirement_ids}
    ).json()["data"]
    if approve:
        api.post(f"{base}/{tc['id']}/approve", headers={"If-Match": '"1"'})
    return tc


def edit_requirement(api: Api, pid: str, req: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return api.patch(
        f"/api/v1/projects/{pid}/requirements/{req['id']}",
        json=changes,
        headers={"If-Match": f'"{req["current_version_no"]}"'},
    ).json()["data"]


# ---- traceability and impact --------------------------------------------------------------------


def test_traceability_links_requirements_to_cases_scripts_and_flags_outdated(
    owner: Api, project: dict[str, Any]
) -> None:
    pid = project["id"]
    req = requirement(owner, pid, "A registered user can sign in")
    other = requirement(owner, pid, "A user can reset the password")
    tc = case(owner, pid, "Verify that a registered user can sign in", [req["id"]])
    assert tc["current"]["source_refs"][0]["key"] == "REQ-001"
    approved_script(owner, pid, tc["id"])
    m = owner.get(f"/api/v1/projects/{pid}/traceability").json()["data"]
    row = next(r for r in m["rows"] if r["key"] == "REQ-001")
    assert row["approved_test_cases"] == 1 and row["scripts"][0]["key"] == "AUTO-001"
    assert m["summary"] == {"requirements": 2, "approved": 2, "covered": 1, "with_outdated_tests": 0, "automated": 1}
    uncovered = owner.get(f"/api/v1/projects/{pid}/traceability?uncovered=true").json()["data"]["rows"]
    assert [r["key"] for r in uncovered] == [other["key"]]

    edit_requirement(owner, pid, req, title="A registered user can sign in with email or phone")
    row = owner.get(f"/api/v1/projects/{pid}/traceability/requirements/{req['id']}").json()["data"]
    assert row["version"] == 2 and row["test_cases"][0]["outdated"] and row["test_cases"][0]["cited_version"] == 1


def test_impact_analysis_finds_what_a_change_touches_and_applies_only_decisions(
    owner: Api, project: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    auth = owner.post(f"/api/v1/projects/{pid}/modules", json={"name": "Auth"}).json()["data"]
    profile = owner.post(f"/api/v1/projects/{pid}/modules", json={"name": "Profile"}).json()["data"]
    owner.put(f"/api/v1/projects/{pid}/modules/{auth['id']}/connections", json={"to_module_ids": [profile["id"]]})
    req = requirement(owner, pid, "Sign in with email", auth["id"])
    assert (
        owner.post(f"/api/v1/projects/{pid}/requirements/{req['id']}/impact", json={}).json()["code"]
        == "nothing_changed"
    )
    keep = case(owner, pid, "Verify that a user signs in with email", [req["id"]])
    drop = case(owner, pid, "Verify that the remember-me box is shown", [req["id"]])
    update = case(owner, pid, "Verify that a wrong password is refused", [req["id"]])
    req2 = edit_requirement(owner, pid, req, title="Sign in with email or phone")

    a = owner.post(f"/api/v1/projects/{pid}/requirements/{req['id']}/impact", json={}).json()["data"]
    assert (a["from_version"], a["to_version"]) == (1, 2)
    assert {m["name"]: m["relation"] for m in a["impact"]["modules"]} == {"Auth": "direct", "Profile": "connected"}
    assert {c["key"] for c in a["impact"]["test_cases"]} == {keep["key"], drop["key"], update["key"]}
    assert all(s["kind"] == "review" for s in a["suggestions"]) and len(a["suggestions"]) == 3
    url = f"/api/v1/projects/{pid}/impact-analyses/{a['id']}"
    assert owner.post(f"{url}/suggest").json()["code"] == "ai_not_configured"

    ai_runtime.set_llm_provider(
        ScriptedProvider(
            [
                {
                    "summary": "Phone sign-in added",
                    "updates": [
                        {
                            "test_case_key": update["key"],
                            "action": "update",
                            "title": "Verify that a wrong password is refused for email and phone",
                            "expected_result": "An error is shown.",
                            "steps": ["Enter a phone number", "Enter a wrong password"],
                            "reason": "phone",
                        },
                        {
                            "test_case_key": "TC_999",
                            "action": "update",
                            "title": "Verify that unknown",
                            "expected_result": "x",
                            "steps": [],
                            "reason": "not a linked case",
                        },
                    ],
                    "new_cases": [
                        {
                            "title": "Verify that a user signs in with a phone number",
                            "expected_result": "The dashboard is shown.",
                            "steps": [],
                            "test_type": "regression",
                            "priority": "high",
                            "reason": "new behaviour",
                        },
                        {
                            "title": "Check phone format",
                            "expected_result": "x",
                            "steps": [],
                            "test_type": "negative",
                            "priority": "low",
                            "reason": "bad title",
                        },
                    ],
                }
            ]
        )
    )
    owner.post(f"{url}/suggest")
    run_pending(session_factory)
    a = owner.get(url).json()["data"]
    kinds = [s["kind"] for s in a["suggestions"]]
    assert kinds.count("update") == 1 and kinds.count("new") == 1, "unknown keys and bad titles are dropped"
    by = {(s["kind"], s.get("key")): s for s in a["suggestions"]}

    def decide(sid: str, action: str) -> Any:
        return owner.post(f"{url}/suggestions/{sid}", json={"action": action})

    assert decide(by[("review", keep["key"])]["id"], "apply").json()["code"] == "invalid_action"
    decide(by[("review", keep["key"])]["id"], "keep")
    decide(by[("review", drop["key"])]["id"], "obsolete")
    decide(by[("update", update["key"])]["id"], "apply")
    decide(by[("review", update["key"])]["id"], "dismiss")
    created = decide(by[("new", None)]["id"], "create").json()["data"]
    assert decide(by[("new", None)]["id"], "create").json()["code"] == "already_decided"
    assert created["status"] == "closed"

    tcs = {t["key"]: t for t in owner.get(f"/api/v1/projects/{pid}/test-cases").json()["data"]}
    assert tcs[drop["key"]]["status"] == "rejected"
    assert tcs[update["key"]]["status"] == "draft" and tcs[update["key"]]["approved_version_no"] == 1, (
        "never overwritten"
    )
    assert tcs[update["key"]]["current"]["title"].endswith("for email and phone")
    new_key = next(s["created_key"] for s in created["suggestions"] if s["kind"] == "new")
    assert tcs[new_key]["status"] == "draft"
    trace = owner.get(f"/api/v1/projects/{pid}/traceability/requirements/{req2['id']}").json()["data"]
    outdated = {c["key"]: c["outdated"] for c in trace["test_cases"]}
    assert outdated == {keep["key"]: False, drop["key"]: True, update["key"]: False, new_key: False}


# ---- analytics ----------------------------------------------------------------------------------


def test_analytics_counts_stored_data_only(owner: Api, project: dict[str, Any]) -> None:
    pid = project["id"]
    empty = owner.get(f"/api/v1/projects/{pid}/analytics").json()["data"]
    assert empty["totals"]["coverage_pct"] is None and empty["totals"]["pass_rate_pct"] is None
    assert len(empty["execution_trend"]) == 30 and sum(d["passed"] for d in empty["execution_trend"]) == 0
    mod = owner.post(f"/api/v1/projects/{pid}/modules", json={"name": "Auth"}).json()["data"]
    req = requirement(owner, pid, "Sign in", mod["id"])
    requirement(owner, pid, "Sign out", mod["id"])
    tc = case(owner, pid, "Verify that a registered user can sign in", [req["id"]])
    owner.patch(
        f"/api/v1/projects/{pid}/test-cases/{tc['id']}", json={"module_id": mod["id"]}, headers={"If-Match": '"1"'}
    )
    owner.post(f"/api/v1/projects/{pid}/test-cases/{tc['id']}/approve", headers={"If-Match": '"2"'})
    data = owner.get(f"/api/v1/projects/{pid}/analytics?module_id={mod['id']}").json()["data"]
    assert (
        data["totals"]["approved_requirements"],
        data["totals"]["covered_requirements"],
        data["totals"]["coverage_pct"],
    ) == (2, 1, 50)
    assert data["module_coverage"] == [
        {
            "module_id": mod["id"],
            "module": "Auth",
            "approved_requirements": 2,
            "covered_requirements": 1,
            "test_cases": 1,
        }
    ]
    assert {b["severity"] for b in data["bug_severity"]} >= {"blocker", "trivial", "unset"}


# ---- collaboration ------------------------------------------------------------------------------


def test_comments_mentions_assignments_and_inbox(
    owner: Api, project: dict[str, Any], client: TestClient, outsider: Api
) -> None:
    pid = project["id"]
    engineer = register(client, "eng@example.com", "Erin Engineer")
    viewer = register(client, "view@example.com", "Vic Viewer")
    add_member(owner, pid, engineer, "qa_engineer")
    add_member(owner, pid, viewer, "viewer")
    req = requirement(owner, pid, "A user can sign in")
    base = f"/api/v1/projects/{pid}/comments"
    target = {"entity_type": "requirement", "entity_id": req["id"]}
    bad = owner.post(base, json=target | {"body": "hi @Oscar", "mentions": [outsider.user["id"]]})
    assert bad.json()["code"] == "invalid_mention"
    owner.post(base, json=target | {"body": "@Erin can you check this?", "mentions": [engineer.user["id"]]})
    inbox = engineer.get("/api/v1/notifications").json()["data"]
    assert inbox["unread"] == 1 and inbox["items"][0]["kind"] == "mention"
    assert "REQ-001" in inbox["items"][0]["summary"]

    reply = viewer.post(base, json=target | {"body": "Viewers can discuss too"}).json()["data"]
    assert [c["author_name"] for c in reply["comments"]] == ["Olivia Owner", "Vic Viewer"]
    theirs = reply["comments"][1]["id"]
    assert owner.patch(f"{base}/{theirs}", json={"body": "edited"}).status_code == 403
    assert (
        viewer.put(
            f"/api/v1/projects/{pid}/assignments", json=target | {"assignee_id": engineer.user["id"]}
        ).status_code
        == 403
    )
    owner.put(f"/api/v1/projects/{pid}/assignments", json=target | {"assignee_id": engineer.user["id"]})
    owner.post(base, json=target | {"body": "Ready for review"})
    kinds = [n["kind"] for n in engineer.get("/api/v1/notifications?unread=true").json()["data"]["items"]]
    assert kinds == ["comment", "assignment", "mention"]
    mine = engineer.get("/api/v1/me/assignments").json()["data"]
    assert [(m["entity_type"], m["label"]) for m in mine] == [("requirement", "REQ-001")]
    assert engineer.post("/api/v1/notifications/read").json()["data"]["unread"] == 0
    thread = owner.get(f"{base}?entity_type=requirement&entity_id={req['id']}").json()["data"]
    assert thread["assignee"]["name"] == "Erin Engineer" and len(thread["comments"]) == 3
    assert outsider.get(f"{base}?entity_type=requirement&entity_id={req['id']}").status_code == 404


# ---- GitHub and CI ------------------------------------------------------------------------------


@pytest.fixture
def fake_github(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    pushed: dict[str, Any] = {}
    monkeypatch.setattr(
        gh, "repository", lambda token, name: {"default_branch": "main", "login": "qa-bot", "private": True}
    )

    def open_pr(token: str, name: str, **kw: Any) -> dict[str, Any]:
        pushed.update(kw, token=token, repository=name)
        return {"commit_sha": "abc123", "number": 7, "url": f"https://github.com/{name}/pull/7"}

    monkeypatch.setattr(gh, "open_pull_request", open_pr)
    return pushed


def test_github_pushes_an_approved_suite_with_a_workflow(
    owner: Api, project: dict[str, Any], fake_github: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    token = "github_pat_" + "x" * 40
    from tests.test_phase4 import approved_case

    tc = approved_case(owner, pid)
    draft = owner.post(
        f"/api/v1/projects/{pid}/automation/scripts", json={"name": "Login", "test_case_ids": [tc["id"]], "files": GOOD}
    ).json()["data"]
    assert (
        owner.post(f"/api/v1/projects/{pid}/automation/scripts/{draft['id']}/github").json()["code"]
        == "github_not_connected"
    )
    conn = owner.put(f"/api/v1/projects/{pid}/github", json={"token": token, "repository": "acme/shop"})
    assert conn.json()["data"] == conn.json()["data"] | {
        "connected": True,
        "repository": "acme/shop",
        "base_branch": "main",
    }
    assert token not in conn.text
    with session_factory() as db:
        assert token not in db.execute(select(GitHubConnection.token_encrypted)).scalar_one()
    assert (
        owner.post(f"/api/v1/projects/{pid}/automation/scripts/{draft['id']}/github").json()["code"]
        == "script_not_approved"
    )
    owner.post(f"/api/v1/projects/{pid}/automation/scripts/{draft['id']}/approve", headers={"If-Match": '"1"'})
    pr = owner.post(f"/api/v1/projects/{pid}/automation/scripts/{draft['id']}/github").json()["data"]
    assert pr["pr_url"] == "https://github.com/acme/shop/pull/7" and pr["script_version"] == 1
    files = fake_github["files"]
    assert fake_github["token"] == token and fake_github["base"] == "main"
    assert {
        "e2e/auto-001/work/tests/login.spec.ts",
        "e2e/auto-001/work/pages/LoginPage.ts",
        "e2e/auto-001/fixtures/base.ts",
        "e2e/auto-001/playwright.config.ts",
        "e2e/auto-001/package-lock.json",
        "e2e/auto-001/.aiqa-version",
        ".github/workflows/aiqa-auto-001.yml",
    } <= set(files)
    flow = files[".github/workflows/aiqa-auto-001.yml"]
    assert "E2E_PASSWORD: ${{ secrets.E2E_PASSWORD }}" in flow and "/api/v1/ci/runs" in flow
    assert "secrets.E2E_BASE_URL" not in flow, "reserved names come from repository variables"
    pushes = owner.get(f"/api/v1/projects/{pid}/automation/scripts/{draft['id']}/github").json()["data"]
    assert pushes[0]["pr_number"] == 7


def test_ci_reports_results_with_a_project_token_only(owner: Api, project: dict[str, Any], client: TestClient) -> None:
    pid = project["id"]
    from tests.test_phase4 import approved_case

    tc = approved_case(owner, pid)
    approved_script(owner, pid, tc["id"])
    created = owner.post(f"/api/v1/projects/{pid}/ci-tokens", json={"name": "GitHub Actions"}).json()["data"]
    raw = created["token"]
    assert (
        raw.startswith("aiqa_ci_") and "token" not in owner.get(f"/api/v1/projects/{pid}/ci-tokens").json()["data"][0]
    )

    def post(token: str, **fields: Any) -> Any:
        form = {
            "script_key": "AUTO-001",
            "script_version": "1",
            "commit_sha": "abc",
            "environment": "staging",
            "run_url": "https://github.com/acme/shop/actions/runs/1",
        } | fields
        return client.post(
            "/api/v1/ci/runs",
            headers={"Authorization": f"Bearer {token}"},
            data=form,
            files={"report": ("report.json", json.dumps(REPORT))},
        )

    assert post(owner.token).status_code == 401, "a user session is not a CI token"
    assert post(raw, script_key="AUTO-404").status_code == 404
    ok = post(raw).json()["data"]
    assert ok["run"] == "RUN-001" and ok["status"] == "failed" and ok["totals"]["passed"] == 1
    run = owner.get(f"/api/v1/projects/{pid}/automation/runs").json()["data"][0]
    assert run["source"] == "ci" and run["environment"]["name"] == "staging" and run["ci_url"].endswith("/runs/1")
    detail = owner.get(f"/api/v1/projects/{pid}/automation/runs/{run['id']}").json()["data"]
    assert detail["results"][0]["test_case_key"] == tc["key"]
    stats = owner.get(f"/api/v1/projects/{pid}/analytics").json()["data"]
    assert stats["totals"]["automation_runs"] == 1 and stats["totals"]["pass_rate_pct"] == 0
    owner.delete(f"/api/v1/projects/{pid}/ci-tokens/{created['id']}")
    assert post(raw).status_code == 401, "a revoked token stops working"
