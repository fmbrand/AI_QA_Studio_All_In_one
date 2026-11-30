"""MCP connector: a user's own Claude app (Claude Desktop or Claude Code, on their Pro/Max plan) reads their projects
and saves work back as drafts. The model runs in Anthropic's app; this server only exposes tools.

Transport: MCP Streamable HTTP, stateless, plain JSON responses (no SSE stream needed for request/response tools).
Every call acts as the token's user with their project roles: reading needs any membership, writing needs QA
engineer. Non-members get "Project not found", as in the REST API."""

import json
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import hash_token
from app.models import ConnectorToken, User
from app.models.project import ROLE_RANK
from app.repositories.access import ProjectAccess, get_project_access
from app.schemas.qa import TestCaseIn
from app.services import activity, context, gaps, modules, projects, requirements, test_cases

TOKEN_PREFIX = "aiqa_mcp_"  # noqa: S105 - a public prefix, not a secret
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
SERVER_INFO = {"name": "ai-qa-studio", "title": "AI QA Studio", "version": "1.0.0"}
INSTRUCTIONS = (
    "AI QA Studio holds QA projects: modules, requirements, uploaded documents, gap findings and test cases. "
    "Start with list_projects, then get_project for its modules. Read requirements and search_documents before "
    "writing. create_test_cases saves drafts that a person reviews in AI QA Studio; titles start with "
    "'Verify that', and link each case to the requirements it tests."
)


# ---- tokens -------------------------------------------------------------------------------------


def create_token(db: Session, user: User, name: str) -> tuple[ConnectorToken, str]:
    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    t = ConnectorToken(user_id=user.id, name=name.strip(), prefix=raw[:14], token_hash=hash_token(raw))
    db.add(t)
    db.flush()
    activity.record(db, actor_id=user.id, action="connector_token.created", entity_type="user", entity_id=user.id,
                    summary=f"Connected Claude ({t.name})")  # fmt: skip
    return t, raw


def token_out(t: ConnectorToken) -> dict[str, Any]:
    return {c: getattr(t, c) for c in ("id", "name", "prefix", "created_at", "last_used_at", "revoked_at")}


def list_tokens(db: Session, user: User) -> list[ConnectorToken]:
    stmt = select(ConnectorToken).where(ConnectorToken.user_id == user.id).order_by(ConnectorToken.created_at.desc())
    return list(db.execute(stmt).scalars())


def revoke_token(db: Session, user: User, token_id: uuid.UUID) -> None:
    t = db.get(ConnectorToken, token_id)
    if t is None or t.user_id != user.id:
        raise AppError(404, "not_found", "Connection not found")
    if t.revoked_at is None:
        t.revoked_at = datetime.now(UTC)
        activity.record(db, actor_id=user.id, action="connector_token.revoked", entity_type="user", entity_id=user.id,
                        summary=f"Disconnected Claude ({t.name})")  # fmt: skip


def token_user(db: Session, raw: str) -> User:
    """The active user behind a connector token. Only the MCP endpoint accepts these tokens."""
    t = db.execute(select(ConnectorToken).where(ConnectorToken.token_hash == hash_token(raw))).scalar_one_or_none()
    user = db.get(User, t.user_id) if t is not None and t.revoked_at is None else None
    if t is None or user is None or not user.is_active:
        raise AppError(401, "unauthorized", "Invalid or revoked connector token",
                       headers={"WWW-Authenticate": "Bearer"})  # fmt: skip
    t.last_used_at = datetime.now(UTC)
    return user


# ---- tools --------------------------------------------------------------------------------------


class ProjectArg(BaseModel):
    project_id: uuid.UUID = Field(description="From list_projects")


class NoArgs(BaseModel):
    pass


class RequirementsArgs(ProjectArg):
    module_id: uuid.UUID | None = None
    status: Literal["draft", "approved", "rejected"] | None = None
    query: str | None = Field(default=None, max_length=200, description="Text in the key, title or description")
    limit: int = Field(default=50, ge=1, le=100)


class RequirementArgs(ProjectArg):
    requirement_id: uuid.UUID


class SearchArgs(ProjectArg):
    query: str = Field(min_length=1, max_length=500)
    module_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    k: int = Field(default=8, ge=1, le=20)


class TestCasesArgs(ProjectArg):
    module_id: uuid.UUID | None = None
    requirement_id: uuid.UUID | None = None
    status: Literal["draft", "approved", "rejected"] | None = None
    query: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=50, ge=1, le=100)


class GapsArgs(ProjectArg):
    status: Literal["open", "under_review", "accepted", "rejected", "resolved"] | None = None
    module_id: uuid.UUID | None = None
    limit: int = Field(default=50, ge=1, le=100)


class NewTestCase(TestCaseIn):
    suite_id: None = Field(default=None, exclude=True)  # suites are organised in the app


class CreateTestCasesArgs(ProjectArg):
    test_cases: list[NewTestCase] = Field(min_length=1, max_length=50)


def _access(db: Session, user: User, project_id: uuid.UUID, min_role: str = "viewer") -> ProjectAccess:
    access = get_project_access(db, project_id, user.id)
    if access is None:
        raise AppError(404, "not_found", "Project not found")
    if access.rank < ROLE_RANK[min_role]:
        raise AppError(403, "forbidden", f"This needs the {min_role.replace('_', ' ')} role or higher in the project")
    return access


def _list_projects(db: Session, user: User, _: NoArgs) -> Any:
    rows, _page = projects.list_projects(db, user, None, None, None, 100)
    keep = ("id", "name", "description", "platform", "business_domain", "status")
    return [{**{k: p[k] for k in keep}, "role": p["my_role"]} for p in rows]


def _get_project(db: Session, user: User, a: ProjectArg) -> Any:
    access = _access(db, user, a.project_id)
    p = access.project
    return {"id": p.id, "name": p.name, "description": p.description, "platform": p.platform,
            "business_domain": p.business_domain, "tech_stack": p.tech_stack, "application_url": p.application_url,
            "your_role": access.role, "modules": modules.list_modules(db, p.id)}  # fmt: skip


def _list_requirements(db: Session, user: User, a: RequirementsArgs) -> Any:
    _access(db, user, a.project_id)
    rows, _page = requirements.list_requirements(
        db, a.project_id, status=a.status, type_=None, priority=None, module_id=a.module_id, q=a.query, cursor=None,
        limit=a.limit,
    )  # fmt: skip
    return rows


def _get_requirement(db: Session, user: User, a: RequirementArgs) -> Any:
    _access(db, user, a.project_id)
    return requirements.detail(db, a.project_id, a.requirement_id)


def _search_documents(db: Session, user: User, a: SearchArgs) -> Any:
    _access(db, user, a.project_id)
    return context.search(db, a.project_id, a.query, module_ids=a.module_ids, k=a.k)


def _list_test_cases(db: Session, user: User, a: TestCasesArgs) -> Any:
    _access(db, user, a.project_id)
    filters = {"module_id": a.module_id, "requirement_id": a.requirement_id, "status": a.status, "q": a.query}
    rows, _page = test_cases.list_cases(db, a.project_id, filters, None, a.limit)
    return rows


def _list_gaps(db: Session, user: User, a: GapsArgs) -> Any:
    _access(db, user, a.project_id)
    rows, _page = gaps.list_gaps(db, a.project_id, filters={"status": a.status, "module_id": a.module_id},
                                 cursor=None, limit=a.limit)  # fmt: skip
    return rows


def _create_test_cases(db: Session, user: User, a: CreateTestCasesArgs) -> Any:
    access = _access(db, user, a.project_id, "qa_engineer")
    created = [test_cases.create_manual(db, access, user, tc.model_dump(exclude={"suite_id"}), origin="ai",
                                        via=" via Claude") for tc in a.test_cases]  # fmt: skip
    return {"created": [{"id": tc.id, "key": tc.key, "status": tc.status} for tc in created],
            "note": "Saved as drafts. A reviewer approves them in AI QA Studio."}  # fmt: skip


TOOLS: dict[str, tuple[str, type[BaseModel], Callable[..., Any], bool]] = {
    # name: (description, arguments, handler, writes)
    "list_projects": ("The projects you are a member of, with your role.", NoArgs, _list_projects, False),
    "get_project": ("One project's details and modules (module ids, descriptions, connected modules).",
                    ProjectArg, _get_project, False),
    "list_requirements": ("Requirements of a project, newest first; filter by module, status or text.",
                          RequirementsArgs, _list_requirements, False),
    "get_requirement": ("One requirement with every version and its acceptance criteria.",
                        RequirementArgs, _get_requirement, False),
    "search_documents": ("Search the project's uploaded documents (PRDs, specs). Returns cited passages.",
                         SearchArgs, _search_documents, False),
    "list_test_cases": ("Existing test cases, to avoid duplicates; filter by module, requirement, status or text.",
                        TestCasesArgs, _list_test_cases, False),
    "list_gaps": ("Gap findings (missing or unclear requirements) of a project.", GapsArgs, _list_gaps, False),
    "create_test_cases": ("Save up to 50 test cases as drafts for review. Titles start with 'Verify that'. Link "
                          "requirement_ids for traceability. Needs the QA engineer role.",
                          CreateTestCasesArgs, _create_test_cases, True),
}  # fmt: skip


def tool_list() -> list[dict[str, Any]]:
    out = []
    for name, (description, model, _, writes) in TOOLS.items():
        schema = model.model_json_schema()
        schema.pop("title", None)
        out.append({"name": name, "description": description, "inputSchema": schema,
                    "annotations": {"readOnlyHint": not writes, "destructiveHint": False,
                                    "idempotentHint": not writes, "openWorldHint": False}})  # fmt: skip
    return out


def call_tool(db: Session, user: User, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Tool failures are results with isError, so Claude can read the message and correct itself."""
    if name not in TOOLS:
        raise RpcError(-32602, f"Unknown tool: {name}")
    _, model, handler, writes = TOOLS[name]
    try:
        result = handler(db, user, model.model_validate(arguments or {}))
        if writes:
            db.commit()
    except ValidationError as exc:
        db.rollback()
        return _text(f"Invalid arguments: {exc.errors(include_url=False)}", error=True)
    except AppError as exc:
        db.rollback()
        return _text(exc.detail, error=True)
    return _text(json.dumps(result, default=str, ensure_ascii=False))


def _text(text: str, error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": error}


# ---- JSON-RPC -----------------------------------------------------------------------------------


class RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def handle(db: Session, user: User, message: Any) -> dict[str, Any] | None:
    """One JSON-RPC message. Returns the response, or None for a notification."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _error(None, -32600, "Invalid request")
    if "id" not in message:
        return None  # notifications (initialized, cancelled) need no answer
    msg_id, params = message["id"], message.get("params") or {}
    try:
        return {"jsonrpc": "2.0", "id": msg_id, "result": _dispatch(db, user, message["method"], params)}
    except RpcError as exc:
        return _error(msg_id, exc.code, exc.message)


def _dispatch(db: Session, user: User, method: str, params: dict[str, Any]) -> dict[str, Any]:
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {"listChanged": False}}, "serverInfo": SERVER_INFO,
                "instructions": INSTRUCTIONS}  # fmt: skip
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": tool_list()}
    if method == "tools/call":
        if not isinstance(params.get("name"), str) or not isinstance(params.get("arguments", {}), dict):
            raise RpcError(-32602, "tools/call needs a name and an arguments object")
        return call_tool(db, user, params["name"], params.get("arguments") or {})
    raise RpcError(-32601, f"Method not found: {method}")


def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}
