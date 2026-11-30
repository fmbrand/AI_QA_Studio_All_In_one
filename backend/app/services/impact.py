"""Change impact analysis for a requirement version change.

1. The rules part (no model needed) compares the versions and finds impacted modules (including connected
   ones), the test cases citing the requirement (outdated when they cite the older version), the scripts that
   automate them, and linked gaps and bugs. Each outdated test case becomes a "review" item.
2. With a model, suggestions add "update" items (rewritten cases) and "new" items (regression scenarios).
3. A person decides each item. Accepting never overwrites: an update is a new test case version that goes back
   to draft, a new case is a draft, obsolete rejects the case, keep records that it is still valid."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ai_engine.llm.base import LLMRequest
from ai_engine.prompts import impact as prompt
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.models import ImpactAnalysis, Job, Module, ModuleConnection, Requirement, RequirementVersion, TestCase, User
from app.repositories.access import ProjectAccess
from app.services import activity, ai_runtime, jobs, requirements, test_cases, traceability
from app.services.projects import ensure_active

JOB = "impact_suggestions"
ACTIONS = {"review": {"keep", "obsolete", "dismiss"}, "update": {"apply", "dismiss"}, "new": {"create", "dismiss"}}


def _version(db: Session, req: Requirement, no: int) -> RequirementVersion:
    v = db.execute(
        select(RequirementVersion).where(RequirementVersion.requirement_id == req.id, RequirementVersion.version == no)
    ).scalar_one_or_none()
    if v is None:
        raise AppError(422, "invalid_version", f"{req.key} has no version {no}")
    return v


def _modules(db: Session, project_id: uuid.UUID, ids: set[uuid.UUID]) -> list[dict[str, Any]]:
    if not ids:
        return []
    linked = (
        db.execute(
            select(ModuleConnection).where(
                ModuleConnection.project_id == project_id,
                or_(ModuleConnection.from_module_id.in_(ids), ModuleConnection.to_module_id.in_(ids)),
            )
        )
        .scalars()
        .all()
    )
    connected = {m for c in linked for m in (c.from_module_id, c.to_module_id)} - ids
    names = dict(db.execute(select(Module.id, Module.name).where(Module.id.in_(ids | connected))).all())
    return [{"id": m, "name": names.get(m, ""), "relation": "direct"} for m in ids] + [
        {"id": m, "name": names.get(m, ""), "relation": "connected"} for m in connected
    ]


def analyze(
    db: Session, access: ProjectAccess, user: User, requirement_id: uuid.UUID, from_version: int | None
) -> ImpactAnalysis:
    ensure_active(access)
    req = db.get(Requirement, requirement_id)
    if req is None or req.project_id != access.project_id or req.deleted_at is not None:
        raise not_found("Requirement")
    to_no = req.current_version_no
    if from_version is None:
        approved = db.get(RequirementVersion, req.approved_version_id) if req.approved_version_id else None
        from_version = approved.version if approved and approved.version < to_no else to_no - 1
    if not 1 <= from_version < to_no:
        raise AppError(409, "nothing_changed", f"{req.key} has no earlier version to compare with")
    before, after = _version(db, req, from_version), _version(db, req, to_no)
    diff = requirements.diff(db, access.project_id, req.id, from_version, to_no)
    trace = traceability.requirement_trace(db, access.project_id, req.id)
    impact = {
        "changes": diff["changes"],
        "description_diff": diff["description_diff"],
        "modules": _modules(db, access.project_id, {m for m in (before.module_id, after.module_id) if m}),
        "test_cases": trace["test_cases"],
        "scripts": trace["scripts"],
        "gaps": trace["gaps"],
        "bugs": trace["bugs"],
    }
    impact = json.loads(json.dumps(impact, default=str))  # a snapshot: ids and dates as JSON strings
    suggestions = [
        {
            "id": str(uuid.uuid4()),
            "kind": "review",
            "test_case_id": str(c["id"]),
            "key": c["key"],
            "title": c["title"],
            "reason": f"Cites v{c['cited_version']}; the requirement is now v{to_no}",
            "decision": None,
        }
        for c in trace["test_cases"]
        if c["outdated"]
    ]
    a = ImpactAnalysis(
        project_id=access.project_id,
        requirement_id=req.id,
        from_version=from_version,
        to_version=to_no,
        impact=impact,
        suggestions=suggestions,
        created_by=user.id,
    )
    db.add(a)
    db.flush()
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="impact.analyzed",
        entity_type="requirement",
        entity_id=req.id,
        summary=f"Impact of {req.key} v{from_version}→v{to_no}: {len(trace['test_cases'])} test case(s), "
        f"{len(suggestions)} to review",
    )
    return a


def out(db: Session, a: ImpactAnalysis) -> dict[str, Any]:
    req = db.get(Requirement, a.requirement_id)
    return {
        c: getattr(a, c)
        for c in (
            "id",
            "requirement_id",
            "from_version",
            "to_version",
            "status",
            "impact",
            "suggestions",
            "job_id",
            "error",
            "created_at",
            "updated_at",
        )
    } | {"requirement_key": req.key if req else ""}


def get(db: Session, project_id: uuid.UUID, analysis_id: uuid.UUID) -> ImpactAnalysis:
    a = db.get(ImpactAnalysis, analysis_id)
    if a is None or a.project_id != project_id:
        raise not_found("Impact analysis")
    return a


def list_for(db: Session, project_id: uuid.UUID, requirement_id: uuid.UUID | None) -> list[dict[str, Any]]:
    stmt = select(ImpactAnalysis).where(ImpactAnalysis.project_id == project_id)
    if requirement_id:
        stmt = stmt.where(ImpactAnalysis.requirement_id == requirement_id)
    return [out(db, a) for a in db.execute(stmt.order_by(ImpactAnalysis.created_at.desc()).limit(50)).scalars()]


# ---- AI suggestions -----------------------------------------------------------------------------


def start_suggestions(db: Session, access: ProjectAccess, user: User, analysis_id: uuid.UUID) -> Job:
    ensure_active(access)
    if not ai_runtime.llm_configured(user.id):
        raise ai_runtime.not_configured()
    a = get(db, access.project_id, analysis_id)
    if a.status == "suggesting":
        raise AppError(409, "already_running", "Suggestions are already being written")
    job = jobs.enqueue(db, JOB, project_id=access.project_id, created_by=user.id, payload={"analysis_id": str(a.id)})
    a.status, a.job_id, a.error = "suggesting", job.id, None
    return job


def run_suggestions(db: Session, job: Job, report: Any) -> dict[str, Any]:
    a = db.get(ImpactAnalysis, uuid.UUID(job.input["analysis_id"]))
    if a is None:
        raise AppError(404, "not_found", "The analysis no longer exists")
    req = db.get(Requirement, a.requirement_id)
    assert req is not None
    before, after = _version(db, req, a.from_version), _version(db, req, a.to_version)
    fields = ("title", "description", "acceptance_criteria", "priority", "user_role", "feature")
    linked = {c["key"]: c for c in a.impact["test_cases"]}
    cases = []
    for key in linked:
        tc = db.execute(select(TestCase).where(TestCase.project_id == a.project_id, TestCase.key == key)).scalar_one()
        detail = test_cases.detail(db, a.project_id, tc.id)["current"]
        cases.append(
            {
                "key": key,
                "title": detail["title"],
                "expected_result": detail["expected_result"],
                "steps": detail["steps"],
            }
        )
    pv = ai_runtime.prompt_version_id(db, prompt.TASK, prompt.VERSION, prompt.TEMPLATE_HASH)
    db.commit()
    report("Proposing updates and regression scenarios", 30)
    request = LLMRequest(
        system=prompt.SYSTEM,
        user=prompt.render(
            before={f: getattr(before, f) for f in fields},
            after={f: getattr(after, f) for f in fields},
            changes=a.impact["changes"],
            cases=cases,
            modules=[m["name"] for m in a.impact["modules"]],
        ),
        schema=prompt.SCHEMA,
        schema_name="impact_suggestions",
        max_output_tokens=get_settings().llm_max_output_tokens,
    )
    result, _ = ai_runtime.run_structured(
        db,
        output_model=prompt.ImpactSuggestions,
        request=request,
        task=prompt.TASK,
        prompt_version=pv,
        project_id=a.project_id,
        job_id=job.id,
        retrieved_chunk_ids=[],
    )
    keep = [s for s in a.suggestions if s["kind"] == "review"]
    added = []
    for u in result.updates:
        if u.action != "update" or u.test_case_key not in linked:
            continue  # keep/obsolete are already offered as review choices; unknown keys are dropped
        if not u.title.startswith(test_cases.TITLE_PREFIX):
            continue
        added.append(
            {
                "id": str(uuid.uuid4()),
                "kind": "update",
                "test_case_id": str(linked[u.test_case_key]["id"]),
                "key": u.test_case_key,
                "title": u.title,
                "expected_result": u.expected_result,
                "steps": u.steps,
                "reason": u.reason,
                "decision": None,
            }
        )
    for n in result.new_cases:
        if n.title.startswith(test_cases.TITLE_PREFIX):
            added.append(
                {
                    "id": str(uuid.uuid4()),
                    "kind": "new",
                    "title": n.title,
                    "expected_result": n.expected_result,
                    "steps": n.steps,
                    "test_type": n.test_type,
                    "priority": n.priority,
                    "reason": n.reason,
                    "decision": None,
                }
            )
    a.suggestions = keep + added
    a.impact = a.impact | {"summary": result.summary}
    a.status = "ready"
    return {
        "analysis_id": str(a.id),
        "updates": sum(s["kind"] == "update" for s in added),
        "new_cases": sum(s["kind"] == "new" for s in added),
    }


def mark_failed(db: Session, job: Job) -> None:
    a = db.get(ImpactAnalysis, uuid.UUID(job.input["analysis_id"])) if job.input.get("analysis_id") else None
    if a is not None:
        a.status, a.error = "ready", job.error


# ---- decisions ----------------------------------------------------------------------------------


def decide(
    db: Session, access: ProjectAccess, user: User, analysis_id: uuid.UUID, suggestion_id: str, action: str
) -> ImpactAnalysis:
    ensure_active(access)
    a = get(db, access.project_id, analysis_id)
    items = [dict(s) for s in a.suggestions]
    item = next((s for s in items if s["id"] == suggestion_id), None)
    if item is None:
        raise not_found("Suggestion")
    if item.get("decision"):
        raise AppError(409, "already_decided", "This suggestion was already decided")
    if action not in ACTIONS[item["kind"]]:
        raise AppError(422, "invalid_action", f"Use one of: {', '.join(sorted(ACTIONS[item['kind']]))}")
    req = db.get(Requirement, a.requirement_id)
    assert req is not None
    req_ref = test_cases.requirement_refs(db, access.project_id, [req.id])
    reason = f"Impact of {req.key} v{a.from_version}→v{a.to_version}"
    if action == "apply":
        tc = test_cases.detail(db, access.project_id, uuid.UUID(item["test_case_id"]))
        test_cases.update(
            db,
            access,
            user,
            tc["id"],
            {
                "title": item["title"],
                "expected_result": item["expected_result"],
                "steps": item["steps"],
                "_requirement_refs": req_ref,
            },
            reason,
            f'"{tc["current_version_no"]}"',
        )
    elif action == "create":
        created = test_cases.create_manual(
            db,
            access,
            user,
            {
                "title": item["title"],
                "expected_result": item["expected_result"],
                "steps": item["steps"],
                "test_type": item["test_type"],
                "priority": item["priority"],
                "module_id": None,
                "user_role": None,
                "preconditions": "",
                "extra_refs": req_ref,
            },
        )
        item["created_test_case_id"], item["created_key"] = str(created.id), created.key
    elif action == "obsolete":
        tc = test_cases.detail(db, access.project_id, uuid.UUID(item["test_case_id"]))
        if tc["status"] != "rejected":
            test_cases.set_status(
                db,
                access,
                user,
                tc["id"],
                "rejected",
                f'"{tc["current_version_no"]}"',
                f"Obsolete after {req.key} v{a.to_version}",
            )
    item["decision"], item["decided_by"], item["decided_at"] = action, str(user.id), datetime.now(UTC).isoformat()
    a.suggestions = items
    if all(s.get("decision") for s in items):
        a.status = "closed"
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action=f"impact.{action}",
        entity_type="requirement",
        entity_id=req.id,
        summary=f"{reason}: {action} {item.get('key') or item.get('created_key') or item['title'][:80]}",
    )
    return a
