"""The explore agent: the model drives a sandboxed browser through Playwright MCP to learn pages and locators.

Controls: the browser only reaches the environment's origins (MCP --allowed-origins), only allowlisted tools
are offered, every requested call is logged before it runs, and state-changing tools wait for a person's
approval. Credentials are typed through {{E2E_*}} placeholders that the server fills in, so secret values
never reach the model or the log."""

import json
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ai_engine.llm.base import LLMRequest
from ai_engine.prompts import automation as prompt
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.integrations import sandbox
from app.integrations.mcp_client import MCPClient, MCPError, text_of
from app.models import ExploreAction, ExploreSession, Job, TestEnvironment, User
from app.repositories.access import ProjectAccess
from app.services import activity, ai_runtime, environments, jobs
from app.services.projects import ensure_active

JOB = "automation_explore"
READ_ONLY = {
    "browser_navigate",
    "browser_navigate_back",
    "browser_snapshot",
    "browser_take_screenshot",
    "browser_wait_for",
    "browser_hover",
    "browser_console_messages",
    "browser_network_requests",
    "browser_find",
    "browser_resize",
}
NEEDS_APPROVAL = {
    "browser_click",
    "browser_type",
    "browser_fill_form",
    "browser_select_option",
    "browser_press_key",
    "browser_handle_dialog",
    "browser_drag",
    "browser_drop",
}
# Never offered: browser_evaluate, browser_run_code_unsafe, browser_file_upload, browser_tabs, browser_close,
# browser_emulate_media, browser_network_request (raw requests).
ALLOWED = READ_ONLY | NEEDS_APPROVAL
PLACEHOLDER = re.compile(r"\{\{(E2E_[A-Z0-9_]+)\}\}")
MAX_RESULT = 4000
MAX_SNAPSHOT = 16_000


class ToolSession(Protocol):
    def list_tools(self) -> list[dict[str, Any]]: ...

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...


# ---- API side -----------------------------------------------------------------------------------


def start(db: Session, access: ProjectAccess, user: User, data: dict[str, Any]) -> ExploreSession:
    ensure_active(access)
    if not ai_runtime.llm_configured(user.id):
        raise ai_runtime.not_configured()
    if not sandbox.configured():
        raise sandbox.not_configured()
    env = environments.get_env(db, access.project_id, data["environment_id"])
    environments.require_authorized(env)
    path = (data.get("start_path") or "/").strip()
    if not path.startswith("/"):
        raise AppError(422, "invalid_path", "Give a path on the environment, starting with /")
    sess = ExploreSession(
        project_id=access.project_id,
        environment_id=env.id,
        start_url=env.base_url + path,
        goal=data["goal"].strip(),
        created_by=user.id,
    )
    db.add(sess)
    db.flush()
    job = jobs.enqueue(db, JOB, project_id=access.project_id, created_by=user.id, payload={"session_id": str(sess.id)})
    sess.job_id = job.id
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="explore.started",
        entity_type="explore_session",
        entity_id=sess.id,
        summary=f"Started exploring {sess.start_url}",
    )
    return sess


def get_session(db: Session, project_id: uuid.UUID, session_id: uuid.UUID) -> ExploreSession:
    s = db.get(ExploreSession, session_id)
    if s is None or s.project_id != project_id:
        raise not_found("Explore session")
    return s


def session_out(db: Session, s: ExploreSession, detail: bool = False) -> dict[str, Any]:
    env = db.get(TestEnvironment, s.environment_id)
    out = {
        c: getattr(s, c)
        for c in (
            "id",
            "project_id",
            "environment_id",
            "start_url",
            "goal",
            "status",
            "job_id",
            "steps",
            "summary",
            "findings",
            "error",
            "created_at",
            "updated_at",
        )
    }
    out["environment_name"] = env.name if env else ""
    if detail:
        actions = db.execute(
            select(ExploreAction).where(ExploreAction.session_id == s.id).order_by(ExploreAction.seq)
        ).scalars()
        out["actions"] = [
            {
                c: getattr(a, c)
                for c in (
                    "id",
                    "seq",
                    "tool",
                    "arguments",
                    "reason",
                    "needs_approval",
                    "status",
                    "result",
                    "decided_at",
                    "created_at",
                )
            }
            for a in actions
        ]
    return out


def list_sessions(db: Session, project_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.execute(
        select(ExploreSession)
        .where(ExploreSession.project_id == project_id)
        .order_by(ExploreSession.created_at.desc())
        .limit(50)
    ).scalars()
    return [session_out(db, s) for s in rows]


def decide(
    db: Session, access: ProjectAccess, user: User, session_id: uuid.UUID, action_id: uuid.UUID, approve: bool
) -> ExploreAction:
    s = get_session(db, access.project_id, session_id)
    a = db.get(ExploreAction, action_id)
    if a is None or a.session_id != s.id:
        raise not_found("Action")
    if a.status != "pending":
        raise AppError(409, "already_decided", "This step was already decided")
    a.status, a.decided_by, a.decided_at = ("approved" if approve else "rejected"), user.id, datetime.now(UTC)
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="explore.approved" if approve else "explore.rejected",
        entity_type="explore_session",
        entity_id=s.id,
        summary=f"{'Approved' if approve else 'Refused'} {a.tool} in an explore session",
    )
    return a


def stop(db: Session, access: ProjectAccess, user: User, session_id: uuid.UUID) -> ExploreSession:
    s = get_session(db, access.project_id, session_id)
    if s.status in ("completed", "failed", "cancelled"):
        raise AppError(409, "not_running", "This session has already ended")
    s.status = "cancelled"
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="explore.stopped",
        entity_type="explore_session",
        entity_id=s.id,
        summary="Stopped an explore session",
    )
    return s


# ---- worker side --------------------------------------------------------------------------------


def _fill(value: Any, secrets: dict[str, str]) -> Any:
    if isinstance(value, str):
        return PLACEHOLDER.sub(lambda m: secrets.get(m.group(1), m.group(0)), value)
    if isinstance(value, dict):
        return {k: _fill(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, secrets) for v in value]
    return value


def _redact(text: str, secrets: dict[str, str]) -> str:
    for v in sorted(secrets.values(), key=len, reverse=True):
        if len(v) >= 3:
            text = text.replace(v, "****")
    return text


def _origin(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


def _wait_for_decision(db: Session, action: ExploreAction, sess: ExploreSession, timeout: int) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        db.refresh(action)
        db.refresh(sess)
        if sess.status == "cancelled":
            return "cancelled"
        if action.status != "pending":
            return action.status
        time.sleep(2)
    action.status = "expired"
    return "expired"


def run_agent(
    db: Session, sess: ExploreSession, tools: ToolSession, job: Job, report: Any, secrets: dict[str, str], base_url: str
) -> dict[str, Any]:
    """The step loop, independent of how the browser is reached (tests pass a fake ToolSession)."""
    s = get_settings()
    offered = [
        {
            "name": t["name"],
            "description": t.get("description", "")[:400],
            "input_schema": t.get("inputSchema", {}),
            "needs_approval": t["name"] in NEEDS_APPROVAL,
        }
        for t in tools.list_tools()
        if t["name"] in ALLOWED
    ]
    offered_names = {t["name"] for t in offered}
    origins = {_origin(base_url)}
    pv = ai_runtime.prompt_version_id(db, prompt.EXPLORE_TASK, prompt.EXPLORE_VERSION, prompt.EXPLORE_TEMPLATE_HASH)
    history: list[dict[str, Any]] = []
    findings: dict[str, dict[str, Any]] = {}
    snapshot = ""
    seq = db.execute(
        select(func.coalesce(func.max(ExploreAction.seq), 0)).where(ExploreAction.session_id == sess.id)
    ).scalar_one()
    first = tools.call_tool("browser_navigate", {"url": sess.start_url})
    snapshot = text_of(first)[:MAX_SNAPSHOT]
    seq += 1
    db.add(
        ExploreAction(
            session_id=sess.id,
            project_id=sess.project_id,
            seq=seq,
            tool="browser_navigate",
            arguments={"url": sess.start_url},
            reason="Open the start page",
            status="executed",
            result=_redact(snapshot, secrets)[:MAX_RESULT],
        )
    )
    sess.status = "running"
    db.commit()
    for step in range(1, s.explore_max_steps + 1):
        db.refresh(sess)
        if sess.status == "cancelled":
            break
        report(f"Step {step}", min(95, int(100 * step / s.explore_max_steps)))
        request = LLMRequest(
            system=prompt.EXPLORE_SYSTEM,
            user=prompt.render_explore(
                goal=sess.goal,
                start_url=sess.start_url,
                tools=offered,
                history=history[-12:],
                snapshot=_redact(snapshot, secrets),
                secret_names=sorted(secrets),
                step=step,
                max_steps=s.explore_max_steps,
            ),
            schema=prompt.EXPLORE_SCHEMA,
            schema_name="explore_step",
            max_output_tokens=4000,
        )
        out, _ = ai_runtime.run_structured(
            db,
            output_model=prompt.ExploreStep,
            request=request,
            task=prompt.EXPLORE_TASK,
            prompt_version=pv,
            project_id=sess.project_id,
            job_id=job.id,
            retrieved_chunk_ids=[],
        )
        for f in out.findings:
            findings[f.locator] = f.model_dump()
        sess.findings, sess.summary, sess.steps = list(findings.values()), out.summary, step
        if out.done or out.action is None:
            break
        call = out.action
        try:
            args = json.loads(call.arguments_json or "{}")
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            args = {}
        seq += 1
        action = ExploreAction(
            session_id=sess.id,
            project_id=sess.project_id,
            seq=seq,
            tool=call.tool[:80],
            arguments=args,
            reason=call.reason[:2000],
            status="pending",
            needs_approval=call.tool in NEEDS_APPROVAL,
        )
        db.add(action)
        blocked = None
        if call.tool not in offered_names:
            blocked = f"{call.tool} is not an allowed tool"
        elif call.tool == "browser_navigate" and _origin(str(args.get("url", ""))) not in origins:
            blocked = "Navigation outside the environment is not allowed"
        if blocked:
            action.status, action.result = "blocked", blocked
            history.append({"tool": call.tool, "arguments": args, "outcome": blocked})
            db.commit()
            continue
        if action.needs_approval:
            sess.status = "awaiting_approval"
            db.commit()
            decision = _wait_for_decision(db, action, sess, s.explore_approval_timeout_seconds)
            if decision == "cancelled":
                break
            sess.status = "running"
            if decision != "approved":
                outcome = (
                    "A person refused this step" if decision == "rejected" else "No one approved this step in time"
                )
                action.result = outcome
                history.append({"tool": call.tool, "arguments": args, "outcome": outcome})
                db.commit()
                if decision == "expired":
                    sess.error = "Stopped: a step waited too long for approval"
                    break
                continue
        try:
            result = tools.call_tool(call.tool, _fill(args, secrets))
        except MCPError as exc:
            action.status, action.result = "failed", str(exc)[:MAX_RESULT]
            history.append({"tool": call.tool, "arguments": args, "outcome": f"error: {exc}"})
            db.commit()
            continue
        text = _redact(text_of(result), secrets)
        action.status = "failed" if result.get("isError") else "executed"
        action.result = text[:MAX_RESULT]
        if "### Snapshot" in text or call.tool == "browser_snapshot":
            snapshot = text[:MAX_SNAPSHOT]
        history.append({"tool": call.tool, "arguments": args, "outcome": text[:600]})
        db.commit()
    db.refresh(sess)
    if sess.status != "cancelled":
        sess.status = "completed"
    return {"session_id": str(sess.id), "steps": sess.steps, "findings": len(sess.findings)}


def execute(db: Session, job: Job, report: Any) -> dict[str, Any]:
    sess = db.get(ExploreSession, uuid.UUID(job.input["session_id"]))
    if sess is None:
        raise AppError(404, "not_found", "The session no longer exists")
    if sess.status == "cancelled":
        return {"status": "cancelled"}
    env = db.get(TestEnvironment, sess.environment_id)
    assert env is not None
    environments.require_authorized(env)
    base_url, _, secrets = environments.runtime(env)
    start_url = base_url + sess.start_url.removeprefix(env.base_url)
    origins = ";".join(sorted({_origin(base_url), *(f"{urlsplit(base_url).scheme}://{h}" for h in env.allowed_hosts)}))
    cmd, proc_env = sandbox.get_sandbox().mcp_command(
        {},
        [
            "--headless",
            "--isolated",
            "--browser",
            "chromium",
            "--no-sandbox",
            "--block-service-workers",
            "--ignore-roots",
            "--no-webmcp",
            "--allowed-origins",
            origins,
            "--output-dir",
            "/tmp/mcp",  # noqa: S108 - inside the container's private tmpfs
            "--timeout-navigation",
            "30000",
            "--timeout-action",
            "10000",
        ],
    )
    report("Starting the sandboxed browser", 5)
    original = sess.start_url
    sess.start_url = start_url  # the agent navigates as the container sees the site
    try:
        with MCPClient(cmd, proc_env) as client:
            client.initialize()
            return run_agent(db, sess, client, job, report, secrets, base_url)
    except MCPError as exc:
        raise AppError(502, "mcp_failed", f"The sandboxed browser failed: {exc}") from exc
    finally:
        sess.start_url = original


def mark_failed(db: Session, job: Job) -> None:
    sess = db.get(ExploreSession, uuid.UUID(job.input["session_id"])) if job.input.get("session_id") else None
    if sess is not None and sess.status not in ("completed", "cancelled"):
        sess.status, sess.error = "failed", job.error
