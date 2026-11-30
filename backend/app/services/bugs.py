"""Bug Report Generator: a title (plus optional evidence) in, a complete report out, with every guess marked."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ai_engine.grounding import check_citations
from ai_engine.llm.base import LLMRequest
from ai_engine.prompts import bug_report as prompt
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.core.ids import uuid7
from app.core.pagination import page_meta, paginate
from app.integrations.storage import get_storage
from app.models import Attachment, BugReport, Job, Module, Project, User
from app.repositories.access import ProjectAccess
from app.services import activity, ai_runtime, jobs, sources
from app.services.designs import model_image
from app.services.documents import StagedFile
from app.services.keys import next_key
from app.services.modules import get_module
from app.services.projects import ensure_active, require_version

JOB = "bug_generation"
MAX_IMAGES = 5
EDITABLE = (
    "title",
    "description",
    "environment",
    "preconditions",
    "steps",
    "expected_result",
    "actual_result",
    "severity",
    "priority",
    "suggested_root_cause",
    "module_id",
    "needs_confirmation",
    "style",
    "status",
)


def create(db: Session, access: ProjectAccess, user: User, fields: dict[str, Any],
           files: list[StagedFile]) -> tuple[BugReport, Job]:  # fmt: skip
    ensure_active(access)
    if not ai_runtime.llm_configured(user.id):
        raise ai_runtime.not_configured()
    if fields.get("module_id"):
        get_module(db, access.project_id, fields["module_id"])
    bug = BugReport(project_id=access.project_id, key=next_key(db, access.project_id, "bug"), created_by=user.id,
                    status="generating", **fields)  # fmt: skip
    db.add(bug)
    db.flush()
    for f in files:
        key = f"projects/{access.project_id}/bugs/{bug.id}/{uuid7()}{f.ftype.extension}"
        with f.path.open("rb") as fh:
            get_storage().put(key, fh)
        db.add(
            Attachment(
                project_id=access.project_id,
                entity_type="bug_report",
                entity_id=bug.id,
                filename=f.filename,
                content_type=f.ftype.content_type,
                size_bytes=f.size,
                storage_key=key,
                created_by=user.id,
            )
        )
    job = jobs.enqueue(db, JOB, project_id=access.project_id, created_by=user.id, payload={"bug_id": str(bug.id)})
    bug.job_id = job.id
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="bug.created",
        entity_type="bug_report",
        entity_id=bug.id,
        summary=f"Reported {bug.key}: {bug.title[:200]}",
    )
    return bug, job


def attachments(db: Session, bug_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Attachment]]:
    out: dict[uuid.UUID, list[Attachment]] = {b: [] for b in bug_ids}
    if bug_ids:
        for a in db.execute(select(Attachment).where(Attachment.entity_type == "bug_report",
                                                     Attachment.entity_id.in_(bug_ids))
                            .order_by(Attachment.created_at)).scalars():  # fmt: skip
            out[a.entity_id].append(a)
    return out


def run(db: Session, job: Job, report: Any) -> dict[str, Any]:
    bug = db.get(BugReport, uuid.UUID(job.input["bug_id"]))
    if bug is None or bug.deleted_at is not None:
        raise AppError(404, "not_found", "The bug report was deleted")
    project = db.get(Project, bug.project_id)
    assert project is not None
    modules = list(db.execute(select(Module).where(Module.project_id == project.id).order_by(Module.name)).scalars())
    files = attachments(db, [bug.id])[bug.id]
    images = []
    for a in [a for a in files if a.content_type.startswith("image/")][:MAX_IMAGES]:
        with get_storage().open(a.storage_key) as fh:
            images.append(model_image(fh.read(), a.content_type))
    module_ids = [bug.module_id] if bug.module_id else None
    built = sources.empty()
    sources.requirements(db, built, project.id, module_ids=module_ids, statuses=("approved", "draft"), limit=60)
    sources.designs(db, built, project.id, module_ids=module_ids, approved_only=False, limit=60)
    sources.passages(db, built, project.id, query=f"{bug.title} {bug.reported_actual}", module_ids=module_ids, k=6)
    pv = ai_runtime.prompt_version_id(db, prompt.TASK, prompt.VERSION, prompt.TEMPLATE_HASH)
    db.commit()
    report("Writing the bug report", 30)
    module = next((m.name for m in modules if m.id == bug.module_id), "")
    reported = {"title": bug.title, "module": module, "platform": bug.platform or "",
                "browser_or_device": bug.device or "",
                "actual_behaviour": bug.reported_actual, "notes": bug.reported_notes}  # fmt: skip
    request = LLMRequest(
        system=prompt.SYSTEM,
        user=prompt.render_user(project={"name": project.name, "platform": project.platform,
                                         "domain": project.business_domain}, modules=[m.name for m in modules],
                                report=reported, style=bug.style,
                                attachments=[f"{a.filename} ({a.content_type})" for a in files], sources=built[0]),
        schema=prompt.SCHEMA, schema_name="bug_report", max_output_tokens=get_settings().llm_max_output_tokens,
        images=images,
    )  # fmt: skip
    out, generation_id = ai_runtime.run_structured(
        db, output_model=prompt.BugOutput, request=request, task=prompt.TASK, prompt_version=pv,
        project_id=project.id, job_id=job.id,
        retrieved_chunk_ids=[s.ref["chunk_id"] for s in built[1].values() if s.ref.get("chunk_id")],
    )  # fmt: skip

    # The rules below hold even when the model ignores its instructions.
    confirm = set(out.needs_confirmation)
    has_evidence = bool(bug.reported_actual.strip() or bug.reported_notes.strip() or images)
    steps = [{"text": s.text, "basis": s.basis if has_evidence else "inferred"} for s in out.steps]
    preconditions = [{"text": s.text, "basis": s.basis} for s in out.preconditions]
    if any(s["basis"] == "inferred" for s in steps) or not steps:
        confirm.add("steps")
    if any(s["basis"] == "inferred" for s in preconditions):
        confirm.add("preconditions")
    expected_refs, _ = check_citations(out.expected_citations, built[1])
    if not expected_refs:
        confirm.add("expected_result")  # no requirement or design defines the expectation
    if out.actual_result.basis == "inferred":
        confirm.add("actual_result")
    environment = out.environment if (bug.platform or bug.device) else "Needs confirmation"
    if not (bug.platform or bug.device):
        confirm.add("environment")
    cause, cause_refs = None, []
    if out.suggested_root_cause is not None:
        cause_refs, _ = check_citations(out.suggested_root_cause.citations, built[1])
        cause = out.suggested_root_cause.text if cause_refs else None  # no evidence, no root cause

    bug.title = out.title.strip()[:300] or bug.title
    bug.description, bug.environment, bug.preconditions, bug.steps = out.description, environment, preconditions, steps
    bug.expected_result, bug.actual_result = out.expected_result, out.actual_result.text
    bug.severity, bug.priority, bug.suggested_root_cause = out.severity, out.priority, cause
    if bug.module_id is None and out.related_module:
        bug.module_id = next((m.id for m in modules if m.name.lower() == out.related_module.lower()), None)
    order = ("environment", "preconditions", "steps", "expected_result", "actual_result", "severity", "priority")
    bug.needs_confirmation = [f for f in order if f in confirm]
    bug.source_refs = [*expected_refs, *({**r, "for": "root_cause"} for r in cause_refs)]
    bug.status, bug.error, bug.ai_generation_id = "draft", None, generation_id
    bug.version += 1
    activity.record(
        db,
        project_id=project.id,
        actor_id=job.created_by,
        action="bug.generated",
        entity_type="bug_report",
        entity_id=bug.id,
        summary=f"AI drafted {bug.key}",
    )
    return {"bug_id": str(bug.id), "key": bug.key, "needs_confirmation": bug.needs_confirmation,
            "root_cause_dropped": out.suggested_root_cause is not None and cause is None}  # fmt: skip


def mark_failed(db: Session, job: Job) -> None:
    bug = db.get(BugReport, uuid.UUID(job.input["bug_id"]))
    if bug is not None:
        bug.status, bug.error = "failed", job.error


# ---- reading and editing ------------------------------------------------------------------------


def bug_out(bug: BugReport, files: list[Attachment]) -> dict[str, Any]:
    out = {c: getattr(bug, c) for c in (
        "id", "project_id", "key", "status", "style", "title", "module_id", "platform", "device", "reported_actual",
        "reported_notes", "description", "environment", "preconditions", "steps", "expected_result", "actual_result",
        "severity", "priority", "suggested_root_cause", "needs_confirmation", "source_refs", "error", "version",
        "job_id", "created_at", "updated_at",
    )}  # fmt: skip
    out["attachments"] = [{"id": a.id, "filename": a.filename, "content_type": a.content_type,
                           "size_bytes": a.size_bytes}
                          for a in files]  # fmt: skip
    return out


def get_bug(db: Session, project_id: uuid.UUID, bug_id: uuid.UUID) -> BugReport:
    bug = db.execute(select(BugReport).where(BugReport.id == bug_id, BugReport.project_id == project_id,
                                             BugReport.deleted_at.is_(None))).scalar_one_or_none()  # fmt: skip
    if bug is None:
        raise not_found("Bug report")
    return bug


def detail(db: Session, project_id: uuid.UUID, bug_id: uuid.UUID) -> dict[str, Any]:
    bug = get_bug(db, project_id, bug_id)
    return bug_out(bug, attachments(db, [bug.id])[bug.id])


def list_bugs(db: Session, project_id: uuid.UUID, filters: dict[str, Any], cursor: str | None,
              limit: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:  # fmt: skip
    stmt = select(BugReport).where(BugReport.project_id == project_id, BugReport.deleted_at.is_(None))
    for field in ("status", "severity", "priority", "module_id"):
        if filters.get(field):
            stmt = stmt.where(getattr(BugReport, field) == filters[field])
    if filters.get("q"):
        like = f"%{filters['q'].strip()}%"
        stmt = stmt.where(or_(BugReport.key.ilike(like), BugReport.title.ilike(like)))
    rows = list(db.execute(paginate(stmt, BugReport.created_at, BugReport.id, cursor, limit)).scalars())
    rows, page = page_meta(rows, limit, cursor)
    files = attachments(db, [b.id for b in rows])
    return [bug_out(b, files[b.id]) for b in rows], page


def update(db: Session, access: ProjectAccess, user: User, bug_id: uuid.UUID, changes: dict[str, Any],
           if_match: str | None) -> BugReport:  # fmt: skip
    ensure_active(access)
    bug = get_bug(db, access.project_id, bug_id)
    require_version(bug.version, if_match)
    if bug.status == "generating":
        raise AppError(409, "generating", "Wait until the report has been generated")
    if changes.get("module_id"):
        get_module(db, access.project_id, changes["module_id"])
    if changes.get("status") == "final" and bug.needs_confirmation and "needs_confirmation" not in changes:
        raise AppError(
            409,
            "needs_confirmation",
            "Confirm or edit these fields before finalising: " + ", ".join(bug.needs_confirmation),
        )
    before = {f: getattr(bug, f) for f in EDITABLE}
    for field, value in changes.items():
        setattr(bug, field, value)
    b, a = activity.diff(before, {f: getattr(bug, f) for f in EDITABLE})
    if not a:
        raise AppError(409, "no_change", "Nothing changed")
    bug.version += 1
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="bug.updated",
        entity_type="bug_report",
        entity_id=bug.id,
        summary=f"Edited {bug.key}",
        before=b,
        after=a,
    )
    return bug


def delete(db: Session, access: ProjectAccess, user: User, bug_id: uuid.UUID) -> None:
    ensure_active(access)
    bug = get_bug(db, access.project_id, bug_id)
    bug.deleted_at = datetime.now(UTC)
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="bug.deleted",
        entity_type="bug_report",
        entity_id=bug.id,
        summary=f"Deleted {bug.key}",
    )


def get_attachment(db: Session, project_id: uuid.UUID, bug_id: uuid.UUID, attachment_id: uuid.UUID) -> Attachment:
    get_bug(db, project_id, bug_id)
    a = db.get(Attachment, attachment_id)
    if a is None or a.entity_id != bug_id or a.project_id != project_id:
        raise not_found("Attachment")
    return a
