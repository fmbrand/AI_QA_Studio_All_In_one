"""Gap analysis: compare requirements, designs, business documents and coverage; review the findings."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ai_engine.embeddings import cosine
from ai_engine.grounding import ground
from ai_engine.llm.base import LLMRequest
from ai_engine.prompts import gap_analysis as prompt
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.core.pagination import page_meta, paginate
from app.models import Gap, GapAnalysis, Job, Module, ModuleConnection, Project, TestCase, TestCaseVersion, User
from app.repositories.access import ProjectAccess
from app.services import activity, ai_runtime, jobs, sources
from app.services.keys import next_key
from app.services.modules import get_module
from app.services.projects import ensure_active, require_version

JOB = "gap_analysis"
DUPLICATE_THRESHOLD = 0.92
EDITABLE = ("title", "description", "impact", "suggestion", "priority", "category", "basis", "feature", "module_id")


def start(db: Session, access: ProjectAccess, user: User, module_ids: list[uuid.UUID], include_designs: bool,
          instructions: str | None) -> tuple[GapAnalysis, Job]:  # fmt: skip
    ensure_active(access)
    if not ai_runtime.llm_configured(user.id):
        raise ai_runtime.not_configured()
    for mid in module_ids:
        get_module(db, access.project_id, mid)
    scope = {"module_ids": [str(m) for m in dict.fromkeys(module_ids)], "include_designs": include_designs,
             "instructions": instructions}  # fmt: skip
    job = jobs.enqueue(db, JOB, project_id=access.project_id, created_by=user.id, payload=scope)
    run = GapAnalysis(project_id=access.project_id, job_id=job.id, scope=scope, created_by=user.id)
    db.add(run)
    db.flush()
    job.input = {**scope, "analysis_id": str(run.id)}
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="gap.analysis_started",
        entity_type="gap_analysis",
        entity_id=run.id,
        summary="Started gap analysis",
    )
    return run, job


def _gap_text(g: Gap) -> str:
    return f"{g.title}. {g.description}"


def run(db: Session, job: Job, report: Any) -> dict[str, Any]:
    """One model call per module in scope (or one for the whole project). All calls finish before any gap
    is saved, so a failed run leaves nothing behind."""
    project = db.get(Project, job.project_id)
    assert project is not None
    modules = list(db.execute(select(Module).where(Module.project_id == project.id).order_by(Module.name)).scalars())
    by_id = {m.id: m for m in modules}
    by_name = {m.name.lower(): m.id for m in modules}
    scope_ids = [uuid.UUID(m) for m in job.input.get("module_ids", [])]
    groups: list[list[uuid.UUID] | None] = [[m] for m in scope_ids] or [None]
    existing = list(db.execute(select(Gap).where(Gap.project_id == project.id, Gap.deleted_at.is_(None))).scalars())
    coverage = [f"{k}: {t}" for k, t in db.execute(
        select(TestCase.key, TestCaseVersion.title)
        .join(TestCaseVersion, TestCaseVersion.id == TestCase.current_version_id)
        .where(TestCase.project_id == project.id, TestCase.deleted_at.is_(None), TestCase.status != "rejected")
        .limit(300)
    ).all()]  # fmt: skip
    pv = ai_runtime.prompt_version_id(db, prompt.TASK, prompt.VERSION, prompt.TEMPLATE_HASH)
    db.commit()

    found: list[tuple[Any, uuid.UUID]] = []
    dropped = discarded = calls = 0
    for number, group in enumerate(groups, start=1):
        label = by_id[group[0]].name if group else "the whole project"
        report(f"Analysing {label} ({number} of {len(groups)})", 5 + int(80 * (number - 1) / len(groups)))
        built = sources.empty()
        sources.requirements(db, built, project.id, module_ids=group, statuses=("approved", "draft"))
        if job.input.get("include_designs", True):
            sources.designs(db, built, project.id, module_ids=group, approved_only=False)
        sources.passages(db, built, project.id, query=f"{label} business rules validation errors permissions",
                         module_ids=group, k=8)  # fmt: skip
        if not built[0]:
            continue
        connected = []
        if group:
            connected = [by_id[c].name for c in db.execute(select(ModuleConnection.to_module_id).where(
                ModuleConnection.from_module_id == group[0])).scalars() if c in by_id]  # fmt: skip
        request = LLMRequest(
            system=prompt.SYSTEM,
            user=prompt.render_user(project={"name": project.name, "platform": project.platform,
                                             "domain": project.business_domain},
                                    modules=[m.name for m in modules], connected=connected, focus=label,
                                    existing_gaps=[f"{g.key}: {g.title}" for g in existing], coverage=coverage,
                                    instructions=job.input.get("instructions"), sources=built[0]),
            schema=prompt.SCHEMA, schema_name="gap_analysis", max_output_tokens=get_settings().llm_max_output_tokens,
        )  # fmt: skip
        output, generation_id = ai_runtime.run_structured(
            db, output_model=prompt.GapOutput, request=request, task=prompt.TASK, prompt_version=pv,
            project_id=project.id, job_id=job.id,
            retrieved_chunk_ids=[s.ref["chunk_id"] for s in built[1].values() if s.ref.get("chunk_id")],
        )  # fmt: skip
        calls += 1
        result = ground(output.gaps, built[1])
        dropped += result.dropped_citations
        discarded += result.discarded_uncited
        found.extend((g, generation_id) for g in result.kept)

    report("Checking for duplicates", 88)
    embedder = ai_runtime.get_embedder()
    new_vecs = embedder.embed([f"{g.item.title}. {g.item.description}" for g, _ in found]) if found else []
    old_vecs = embedder.embed([_gap_text(g) for g in existing]) if existing and found else []
    kept: list[tuple[Any, uuid.UUID, list[float]]] = []
    created, merged, flagged = [], 0, 0
    analysis_id = uuid.UUID(job.input["analysis_id"])
    for (g, gen_id), vec in zip(found, new_vecs, strict=True):
        if any(cosine(vec, k[2]) >= DUPLICATE_THRESHOLD for k in kept):
            merged += 1
            continue
        kept.append((g, gen_id, vec))
        dup = next((existing[i].id for i, old in enumerate(old_vecs) if cosine(vec, old) >= DUPLICATE_THRESHOLD), None)
        flagged += dup is not None
        item = g.item
        gap = Gap(project_id=project.id, key=next_key(db, project.id, "gap"), analysis_id=analysis_id,
                  module_id=by_name.get((item.module or "").lower()),
                  feature=(item.feature or None) and item.feature[:200],
                  category=item.category, title=item.title[:300], description=item.description, impact=item.impact,
                  suggestion=item.suggestion, priority=item.priority, confidence=item.confidence, basis=item.basis,
                  evidence=g.source_refs, possible_duplicate_of=dup, ai_generation_id=gen_id,
                  created_by=job.created_by)  # fmt: skip
        db.add(gap)
        db.flush()
        created.append(gap.key)
    summary = {"created": len(created), "keys": created, "discarded_unevidenced": discarded,
               "dropped_citations": dropped, "merged_duplicates": merged, "possible_duplicates": flagged,
               "model_calls": calls}  # fmt: skip
    run_row = db.get(GapAnalysis, analysis_id)
    if run_row is not None:
        run_row.summary = summary
    activity.record(
        db,
        project_id=project.id,
        actor_id=job.created_by,
        action="gap.analysis_finished",
        entity_type="gap_analysis",
        entity_id=analysis_id,
        summary=f"Gap analysis found {len(created)} gap(s)",
    )
    return summary


# ---- reading and review -------------------------------------------------------------------------


def gap_out(g: Gap, duplicate_key: str | None = None) -> dict[str, Any]:
    out = {c: getattr(g, c) for c in (
        "id", "project_id", "key", "analysis_id", "module_id", "feature", "category", "title", "description", "impact",
        "suggestion", "priority", "confidence", "basis", "evidence", "status", "resolution_note",
        "possible_duplicate_of", "version", "reviewed_at", "created_at", "updated_at",
    )}  # fmt: skip
    out["possible_duplicate_key"] = duplicate_key
    return out


def list_gaps(db: Session, project_id: uuid.UUID, *, filters: dict[str, Any], cursor: str | None,
              limit: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:  # fmt: skip
    stmt = select(Gap).where(Gap.project_id == project_id, Gap.deleted_at.is_(None))
    for field in ("status", "priority", "basis", "category", "module_id", "analysis_id"):
        if filters.get(field):
            stmt = stmt.where(getattr(Gap, field) == filters[field])
    if filters.get("q"):
        like = f"%{filters['q'].strip()}%"
        stmt = stmt.where(or_(Gap.key.ilike(like), Gap.title.ilike(like), Gap.description.ilike(like)))
    rows = list(db.execute(paginate(stmt, Gap.created_at, Gap.id, cursor, limit)).scalars())
    rows, page = page_meta(rows, limit, cursor)
    dup_ids = {g.possible_duplicate_of for g in rows if g.possible_duplicate_of}
    keys = dict(db.execute(select(Gap.id, Gap.key).where(Gap.id.in_(dup_ids))).all()) if dup_ids else {}
    return [gap_out(g, keys.get(g.possible_duplicate_of)) for g in rows], page


def get_gap(db: Session, project_id: uuid.UUID, gap_id: uuid.UUID) -> Gap:
    gap = db.execute(select(Gap).where(Gap.id == gap_id, Gap.project_id == project_id, Gap.deleted_at.is_(None))
                     ).scalar_one_or_none()  # fmt: skip
    if gap is None:
        raise not_found("Gap")
    return gap


def detail(db: Session, project_id: uuid.UUID, gap_id: uuid.UUID) -> dict[str, Any]:
    gap = get_gap(db, project_id, gap_id)
    dup = db.get(Gap, gap.possible_duplicate_of) if gap.possible_duplicate_of else None
    return gap_out(gap, dup.key if dup else None)


def update(db: Session, access: ProjectAccess, user: User, gap_id: uuid.UUID, changes: dict[str, Any],
           if_match: str | None) -> Gap:  # fmt: skip
    """Edit fields and/or move the review status (open, under_review, accepted, rejected, resolved)."""
    ensure_active(access)
    gap = get_gap(db, access.project_id, gap_id)
    require_version(gap.version, if_match)
    if changes.get("module_id"):
        get_module(db, access.project_id, changes["module_id"])
    before = {f: getattr(gap, f) for f in (*EDITABLE, "status", "resolution_note")}
    for field, value in changes.items():
        setattr(gap, field, value)
    b, a = activity.diff(before, {f: getattr(gap, f) for f in before})
    if not a:
        raise AppError(409, "no_change", "Nothing changed")
    gap.version += 1
    if "status" in a:
        gap.reviewed_by, gap.reviewed_at = user.id, datetime.now(UTC)
    activity.record(db, project_id=access.project_id, actor_id=user.id, action="gap.updated", entity_type="gap",
                    entity_id=gap.id, summary=f"Updated {gap.key}" + (f" → {gap.status}" if "status" in a else ""),
                    before=b, after=a)  # fmt: skip
    return gap


def bulk_status(db: Session, access: ProjectAccess, user: User, items: list[tuple[uuid.UUID, int]],
                status: str) -> dict[str, list[str]]:  # fmt: skip
    changed, skipped, stale = [], [], []
    for gid, seen in dict(items).items():
        gap = db.execute(select(Gap).where(Gap.id == gid, Gap.project_id == access.project_id,
                                           Gap.deleted_at.is_(None))).scalar_one_or_none()  # fmt: skip
        if gap is not None and gap.version != seen:
            stale.append(str(gid))
        elif gap is None or gap.status == status:
            skipped.append(str(gid))
        else:
            update(db, access, user, gid, {"status": status}, f'"{seen}"')
            changed.append(str(gid))
    return {"changed": changed, "skipped": skipped, "stale": stale}


def delete(db: Session, access: ProjectAccess, user: User, gap_id: uuid.UUID) -> None:
    ensure_active(access)
    gap = get_gap(db, access.project_id, gap_id)
    gap.deleted_at = datetime.now(UTC)
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="gap.deleted",
        entity_type="gap",
        entity_id=gap.id,
        summary=f"Deleted {gap.key}",
    )


def list_runs(db: Session, project_id: uuid.UUID) -> list[GapAnalysis]:
    return list(db.execute(select(GapAnalysis).where(GapAnalysis.project_id == project_id)
                           .order_by(GapAnalysis.created_at.desc()).limit(50)).scalars())  # fmt: skip
