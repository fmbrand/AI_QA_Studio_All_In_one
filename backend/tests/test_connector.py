"""MCP connector: a user's own Claude app reads their projects and saves draft test cases, acting as that user."""

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import Api, add_member, create_project, register
from tests.test_phase5 import requirement

MCP = "/api/v1/mcp"


def connect(api: Api) -> str:
    res = api.post("/api/v1/me/connector-tokens", json={"name": "My laptop"})
    assert res.status_code == 201, res.text
    token = res.json()["data"]["token"]
    assert token.startswith("aiqa_mcp_")
    return token


def rpc(client: TestClient, token: str, method: str, params: dict[str, Any] | None = None, msg_id: int = 1):  # type: ignore[no-untyped-def]
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        body["params"] = params
    return client.post(MCP, json=body, headers={"Authorization": f"Bearer {token}"})


def call(client: TestClient, token: str, tool: str, **arguments: Any) -> tuple[Any, bool]:
    res = rpc(client, token, "tools/call", {"name": tool, "arguments": arguments})
    assert res.status_code == 200, res.text
    result = res.json()["result"]
    text = result["content"][0]["text"]
    return (text if result["isError"] else json.loads(text)), result["isError"]


def test_connector_protocol_and_tools(client: TestClient, owner: Api) -> None:
    pid = create_project(owner)["id"]
    req = requirement(owner, pid, "A customer can apply one coupon per booking")
    token = connect(owner)

    # Handshake: version negotiation, tools capability, notifications get 202.
    res = rpc(client, token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                            "clientInfo": {"name": "test", "version": "1"}})  # fmt: skip
    init = res.json()["result"]
    assert init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"]
    assert init["serverInfo"]["name"] == "ai-qa-studio" and init["instructions"]
    unknown = rpc(client, token, "initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"]
    assert unknown == "2025-11-25"
    note = client.post(MCP, json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                       headers={"Authorization": f"Bearer {token}"})  # fmt: skip
    assert note.status_code == 202
    assert rpc(client, token, "ping").json()["result"] == {}
    assert rpc(client, token, "nope").json()["error"]["code"] == -32601
    assert client.get(MCP).status_code == 405

    tools = {t["name"]: t for t in rpc(client, token, "tools/list").json()["result"]["tools"]}
    assert set(tools) == {"list_projects", "get_project", "list_requirements", "get_requirement",
                          "search_documents", "list_test_cases", "list_gaps", "create_test_cases"}  # fmt: skip
    assert tools["create_test_cases"]["annotations"]["readOnlyHint"] is False
    assert "project_id" in tools["get_project"]["inputSchema"]["properties"]

    projects, _ = call(client, token, "list_projects")
    assert [p["id"] for p in projects] == [pid] and projects[0]["role"] == "owner"
    project, _ = call(client, token, "get_project", project_id=pid)
    assert project["your_role"] == "owner" and project["modules"] == []
    reqs, _ = call(client, token, "list_requirements", project_id=pid, status="approved")
    assert [r["key"] for r in reqs] == [req["key"]]
    detail, _ = call(client, token, "get_requirement", project_id=pid, requirement_id=req["id"])
    assert detail["id"] == req["id"]
    assert call(client, token, "search_documents", project_id=pid, query="coupon")[0] == []
    assert call(client, token, "list_gaps", project_id=pid)[0] == []

    # Writing: drafts, origin ai, linked to the requirement, attributed to the user via Claude.
    created, err = call(client, token, "create_test_cases", project_id=pid, test_cases=[{
        "title": "Verify that a second coupon is rejected", "expected_result": "An error explains one coupon only.",
        "steps": ["Apply coupon A", "Apply coupon B"], "requirement_ids": [req["id"]],
    }])  # fmt: skip
    assert not err and created["created"][0]["status"] == "draft"
    cases, _ = call(client, token, "list_test_cases", project_id=pid, requirement_id=req["id"])
    assert len(cases) == 1 and cases[0]["current"]["origin"] == "ai"
    activity = owner.get(f"/api/v1/projects/{pid}/activity").json()["data"]
    assert any("via Claude" in a["summary"] for a in activity)

    # Bad input and unknown projects come back as tool errors Claude can read; nothing partial is saved.
    batch = [{"title": "Verify that one works", "expected_result": "ok"}, {"title": "", "expected_result": "x"}]
    msg, err = call(client, token, "create_test_cases", project_id=pid, test_cases=batch)
    assert err and "Invalid arguments" in msg
    assert len(call(client, token, "list_test_cases", project_id=pid)[0]) == 1
    assert call(client, token, "get_project", project_id="00000000-0000-0000-0000-000000000000") == (
        "Project not found", True)  # fmt: skip
    assert rpc(client, token, "tools/call", {"name": "drop_tables"}).json()["error"]["code"] == -32602


def test_connector_permissions_and_tokens(client: TestClient, owner: Api, outsider: Api) -> None:
    pid = create_project(owner)["id"]
    viewer = register(client, "viewer@example.com")
    add_member(owner, pid, viewer, "viewer")
    v_token, o_token = connect(viewer), connect(outsider)

    # Viewers read but cannot write; outsiders do not see the project at all.
    assert call(client, v_token, "get_project", project_id=pid)[0]["your_role"] == "viewer"
    msg, err = call(client, v_token, "create_test_cases", project_id=pid,
                    test_cases=[{"title": "Verify that x", "expected_result": "y"}])  # fmt: skip
    assert err and "qa engineer" in msg
    assert call(client, o_token, "list_projects")[0] == []
    assert call(client, o_token, "list_requirements", project_id=pid) == ("Project not found", True)

    # Only connector tokens work here, never a sign-in JWT; connector tokens work nowhere else.
    assert rpc(client, owner.token, "ping").status_code == 401
    assert client.post(MCP, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
    assert client.get("/api/v1/projects", headers={"Authorization": f"Bearer {v_token}"}).status_code == 401
    browser = client.post(MCP, json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                          headers={"Authorization": f"Bearer {v_token}", "Origin": "https://evil.example"})  # fmt: skip
    assert browser.status_code == 403

    # Listing never returns the token; revoking cuts access; other users cannot revoke it.
    listed = viewer.get("/api/v1/me/connector-tokens").json()["data"]
    assert len(listed) == 1 and "token" not in listed[0] and listed[0]["last_used_at"]
    assert outsider.delete(f"/api/v1/me/connector-tokens/{listed[0]['id']}").status_code == 404
    assert viewer.delete(f"/api/v1/me/connector-tokens/{listed[0]['id']}").status_code == 204
    assert rpc(client, v_token, "ping").status_code == 401
