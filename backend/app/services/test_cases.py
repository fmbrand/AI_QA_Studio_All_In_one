"""Test cases: stable TC_ keys, immutable versions, review, AI generation from approved sources, export data."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased

from ai_engine.embeddings import cosine
from ai_engine.grounding import ground
from ai_engine.llm.base import LLMRequest
from ai_engine.prompts import test_case_generation as prompt
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.core.pagination import page_meta, paginate
from app.models import Job, Module, Project, Requirement, RequirementVersion, TestCase, TestCaseVersion, TestSuite, User
from app.repositories.access import ProjectAccess
from app.services import activity, ai_runtime, jobs, sources
from app.services.keys import next_key
from app.services.modules import get_module
from app.services.projects import ensure_active, require_version

JOB = "test_case_generation"
DUPLICATE_THRESHOLD = 0.92
TITLE_PREFIX = "Verify that "
FIELDS = ("module_id", "title", "expected_result", "test_type", "priority", "user_role", "preconditions", "steps")


def check_title(title: str) -> str:
    title = title.strip()
    if not title.startswith(TITLE_PREFIX) or len(title) <= len(TITLE_PREFIX) + 3:
        raise AppError(422, "invalid_title", 'Test case titles must start with "Verify that" and say what is checked')
    return title


# ---- reading ------------------------------------------------------------------------------------


def _version_out(v: TestCaseVersion) -> dict[str, Any]:
    return {c: getattr(v, c) for c in ("id", "version", *FIELDS, "source_refs", "origin", "confidence",
                                        "change_reason", "created_by", "created_at")}  # fmt: skip


def _base(project_id: uuid.UUID):  # type: ignore[no-untyped-def]
    approved = aliased(TestCaseVersion)
    dup = aliased(TestCase)
    return (
        select(TestCase, TestCaseVersion, approved.version, dup.key)
        .join(TestCaseVersion, TestCaseVersion.id == TestCase.current_version_id)
        .outerjoin(approved, approved.id == TestCase.approved_version_id)
        .outerjoin(dup, dup.id == TestCase.possible_duplicate_of)
        .where(TestCase.project_id == project_id, TestCase.deleted_at.is_(None))
    )


def _out(row: Any) -> dict[str, Any]:
    tc, v, approved_no, dup_key = row
    return {"id": tc.id, "project_id": tc.project_id, "key": tc.key, "suite_id": tc.suite_id, "status": tc.status,
            "current_version_no": tc.current_version_no, "approved_version_no": approved_no,
            "possible_duplicate_of": tc.possible_duplicate_of, "possible_duplicate_key": dup_key,
            "rejection_reason": tc.rejection_reason, "created_at": tc.created_at, "updated_at": tc.updated_at,
            "current": _version_out(v)}  # fmt: skip


def filtered(project_id: uuid.UUID, filters: dict[str, Any]):  # type: ignore[no-untyped-def]
    stmt = _base(project_id)
    for field, column in (("status", TestCase.status), ("suite_id", TestCase.suite_id),
                          ("module_id", TestCaseVersion.module_id), ("test_type", TestCaseVersion.test_type),
                          ("priority", TestCaseVersion.priority)):  # fmt: skip
        if filters.get(field):
            stmt = stmt.where(column == filters[field])
    if filters.get("requirement_id"):
        # source_refs is a JSON list; containment finds cases citing that requirement
        stmt = stmt.where(TestCaseVersion.source_refs.contains([{"requirement_id": str(filters["requirement_id"])}]))
    if filters.get("q"):
        like = f"%{filters['q'].strip()}%"
        stmt = stmt.where(or_(TestCase.key.ilike(like), TestCaseVersion.title.ilike(like),
                              TestCaseVersion.expected_result.ilike(like)))  # fmt: skip
    return stmt


def list_cases(db: Session, project_id: uuid.UUID, filters: dict[str, Any], cursor: str | None,
               limit: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:  # fmt: skip
    rows = db.execute(paginate(filtered(project_id, filters), TestCase.created_at, TestCase.id, cursor, limit)).all()

    class _R:
        def __init__(self, r: Any) -> None:
            self.r, self.id, self.created_at = r, r[0].id, r[0].created_at

    wrapped, page = page_meta([_R(r) for r in rows], limit, cursor)
    return [_out(w.r) for w in wrapped], page


def all_for_export(db: Session, project_id: uuid.UUID, filters: dict[str, Any]) -> list[dict[str, Any]]:
    return [_out(r) for r in db.execute(filtered(project_id, filters).order_by(TestCase.key)).all()]


def _get(db: Session, project_id: uuid.UUID, case_id: uuid.UUID) -> TestCase:
    tc = db.execute(select(TestCase).where(TestCase.id == case_id, TestCase.project_id == project_id,
                                           TestCase.deleted_at.is_(None))).scalar_one_or_none()  # fmt: skip
    if tc is None:
        raise not_found("Test case")
    return tc


def detail(db: Session, project_id: uuid.UUID, case_id: uuid.UUID) -> dict[str, Any]:
    row = db.execute(_base(project_id).where(TestCase.id == case_id)).first()
    if row is None:
        raise not_found("Test case")
    out = _out(row)
    versions = db.execute(select(TestCaseVersion).where(TestCaseVersion.test_case_id == case_id)
                          .order_by(TestCaseVersion.version.desc())).scalars()  # fmt: skip
    out["versions"] = [_version_out(v) for v in versions]
    return out


# ---- writing ------------------------------------------------------------------------------------


def _new_case(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, suite_id: uuid.UUID | None,
              values: dict[str, Any], **version_extra: Any) -> TestCase:  # fmt: skip
    tc = TestCase(
        project_id=project_id, key=next_key(db, project_id, "test_case"), suite_id=suite_id, created_by=user_id
    )
    db.add(tc)
    db.flush()
    v = TestCaseVersion(test_case_id=tc.id, project_id=project_id, version=1, created_by=user_id, **values,
                        **version_extra)  # fmt: skip
    db.add(v)
    db.flush()
    tc.current_version_id = v.id
    return tc


def _check_refs(db: Session, project_id: uuid.UUID, module_id: uuid.UUID | None, suite_id: uuid.UUID | None) -> None:
    if module_id:
        get_module(db, project_id, module_id)
    if suite_id:
        suite = db.get(TestSuite, suite_id)
        if suite is None or suite.project_id != project_id:
            raise not_found("Test suite")


def requirement_refs(db: Session, project_id: uuid.UUID, requirement_ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    """Citations a person adds by hand: the requirement at its current version (quote = its title)."""
    if not requirement_ids:
        return []
    rows = db.execute(
        select(Requirement, RequirementVersion)
        .join(RequirementVersion, RequirementVersion.id == Requirement.current_version_id)
        .where(Requirement.project_id == project_id, Requirement.id.in_(requirement_ids),
               Requirement.deleted_at.is_(None))
    ).all()  # fmt: skip
    if len(rows) != len(set(requirement_ids)):
        raise not_found("Requirement")
    return [{"type": "requirement", "requirement_id": str(r.id), "key": r.key, "version": r.current_version_no,
             "quote": v.title} for r, v in rows]  # fmt: skip


def _with_requirements(refs: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in refs if r.get("type") != "requirement"] + new


def create_manual(db: Session, access: ProjectAccess, user: User, data: dict[str, Any],
                  origin: str = "manual", via: str = "") -> TestCase:  # fmt: skip
    ensure_active(access)
    suite_id = data.pop("suite_id", None)
    refs = requirement_refs(db, access.project_id, data.pop("requirement_ids", None) or [])
    refs += data.pop("extra_refs", [])
    _check_refs(db, access.project_id, data.get("module_id"), suite_id)
    data["title"] = check_title(data["title"])
    tc = _new_case(db, access.project_id, user.id, suite_id, data, origin=origin, source_refs=refs)
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="test_case.created",
        entity_type="test_case",
        entity_id=tc.id,
        summary=f"Added {tc.key}{via}: {data['title'][:200]}",
    )
    return tc


def update(db: Session, access: ProjectAccess, user: User, case_id: uuid.UUID, changes: dict[str, Any],
           change_reason: str | None, if_match: str | None) -> TestCase:  # fmt: skip
    """A new version; an approved case returns to draft for re-approval."""
    ensure_active(access)
    tc = _get(db, access.project_id, case_id)
    require_version(tc.current_version_no, if_match)
    current = db.get(TestCaseVersion, tc.current_version_id)
    assert current is not None
    if "suite_id" in changes:
        suite_id = changes.pop("suite_id")
        _check_refs(db, access.project_id, None, suite_id)
        tc.suite_id = suite_id
    refs = current.source_refs
    if "requirement_ids" in changes:
        refs = _with_requirements(refs, requirement_refs(db, access.project_id, changes.pop("requirement_ids") or []))
    if "_requirement_refs" in changes:  # impact analysis: cite the requirement's new version
        refs = _with_requirements(refs, changes.pop("_requirement_refs"))
    values = {f: getattr(current, f) for f in FIELDS} | changes
    values["title"] = check_title(values["title"])
    _check_refs(db, access.project_id, values["module_id"], None)
    b, a = activity.diff({f: getattr(current, f) for f in FIELDS}, values)
    if not a and refs == current.source_refs:
        raise AppError(409, "no_change", "Nothing changed")
    version = TestCaseVersion(test_case_id=tc.id, project_id=access.project_id, version=tc.current_version_no + 1,
                              origin="edit", source_refs=refs, confidence=current.confidence,
                              change_reason=change_reason, created_by=user.id, **values)  # fmt: skip
    db.add(version)
    db.flush()
    was_approved = tc.status == "approved"
    tc.current_version_id, tc.current_version_no, tc.status, tc.rejection_reason = (
        version.id,
        version.version,
        "draft",
        None,
    )
    activity.record(db, project_id=access.project_id, actor_id=user.id, action="test_case.updated",
                    entity_type="test_case", entity_id=tc.id,
                    summary=f"Edited {tc.key} (v{version.version})" + (" — needs re-approval" if was_approved else ""),
                    before=b, after=a)  # fmt: skip
    return tc


def set_status(db: Session, access: ProjectAccess, user: User, case_id: uuid.UUID, status: str,
               if_match: str | None, reason: str | None = None) -> TestCase:  # fmt: skip
    ensure_active(access)
    tc = _get(db, access.project_id, case_id)
    require_version(tc.current_version_no, if_match)
    if tc.status == status:
        raise AppError(409, "no_change", f"{tc.key} is already {status}")
    tc.status, tc.reviewed_by, tc.reviewed_at = status, user.id, datetime.now(UTC)
    tc.approved_version_id = tc.current_version_id if status == "approved" else tc.approved_version_id
    tc.rejection_reason = reason if status == "rejected" else None
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action=f"test_case.{status}",
        entity_type="test_case",
        entity_id=tc.id,
        summary=f"{status.title()} {tc.key} v{tc.current_version_no}",
    )
    return tc


def bulk_status(db: Session, access: ProjectAccess, user: User, items: list[tuple[uuid.UUID, int]],
                status: str) -> dict[str, list[str]]:  # fmt: skip
    changed, skipped, stale = [], [], []
    for cid, seen in dict(items).items():
        tc = db.execute(select(TestCase).where(TestCase.id == cid, TestCase.project_id == access.project_id,
                                               TestCase.deleted_at.is_(None))).scalar_one_or_none()  # fmt: skip
        if tc is not None and tc.current_version_no != seen:
            stale.append(str(cid))
        elif tc is None or tc.status == status:
            skipped.append(str(cid))
        else:
            set_status(db, access, user, cid, status, f'"{seen}"')
            changed.append(str(cid))
    return {"changed": changed, "skipped": skipped, "stale": stale}


def delete(db: Session, access: ProjectAccess, user: User, case_id: uuid.UUID) -> None:
    ensure_active(access)
    tc = _get(db, access.project_id, case_id)
    tc.deleted_at = datetime.now(UTC)
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="test_case.deleted",
        entity_type="test_case",
        entity_id=tc.id,
        summary=f"Deleted {tc.key}",
    )


def list_suites(db: Session, project_id: uuid.UUID) -> list[TestSuite]:
    return list(
        db.execute(select(TestSuite).where(TestSuite.project_id == project_id).order_by(TestSuite.name)).scalars()
    )


def create_suite(db: Session, access: ProjectAccess, user: User, name: str, description: str) -> TestSuite:
    ensure_active(access)
    if any(s.name.lower() == name.strip().lower() for s in list_suites(db, access.project_id)):
        raise AppError(409, "suite_exists", f"A suite named “{name.strip()}” already exists")
    suite = TestSuite(project_id=access.project_id, name=name.strip(), description=description, created_by=user.id)
    db.add(suite)
    db.flush()
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="test_suite.created",
        entity_type="test_suite",
        entity_id=suite.id,
        summary=f"Created suite {suite.name}",
    )
    return suite


# ---- AI generation ------------------------------------------------------------------------------


def start_generation(db: Session, access: ProjectAccess, user: User, params: dict[str, Any],
                     idempotency_key: str | None) -> Job:  # fmt: skip
    ensure_active(access)
    if not ai_runtime.llm_configured(user.id):
        raise ai_runtime.not_configured()
    for mid in params["module_ids"]:
        get_module(db, access.project_id, mid)
    _check_refs(db, access.project_id, None, params.get("suite_id"))
    if idempotency_key:
        existing = db.execute(select(Job).where(Job.project_id == access.project_id, Job.kind == JOB,
                              Job.created_by == user.id, Job.input["idempotency_key"].astext == idempotency_key)
                              ).scalars().first()  # fmt: skip
        if existing:
            return existing
    payload = {k: [str(x) for x in v] if isinstance(v, list) else (str(v) if isinstance(v, uuid.UUID) else v)
               for k, v in params.items()} | {"idempotency_key": idempotency_key}  # fmt: skip
    return jobs.enqueue(db, JOB, project_id=access.project_id, created_by=user.id, payload=payload)


def run_generation(db: Session, job: Job, report: Any) -> dict[str, Any]:
    """Generate from approved requirements, approved designs and accepted gaps; save only grounded cases whose
    title follows the "Verify that" rule. All model calls finish before anything is saved."""
    p = job.input
    project = db.get(Project, job.project_id)
    assert project is not None
    modules = list(db.execute(select(Module).where(Module.project_id == project.id).order_by(Module.name)).scalars())
    by_name = {m.name.lower(): m.id for m in modules}
    module_ids = [uuid.UUID(m) for m in p.get("module_ids", [])] or None
    built = sources.empty()
    sources.requirements(db, built, project.id, module_ids=module_ids, statuses=("approved",),
                         requirement_ids=[uuid.UUID(r) for r in p.get("requirement_ids", [])] or None)  # fmt: skip
    sources.designs(db, built, project.id, module_ids=module_ids, approved_only=True)
    if p.get("include_gaps", True):
        sources.gaps(db, built, project.id, module_ids=module_ids, statuses=("accepted",))
    if not built[0]:
        raise AppError(
            409,
            "nothing_to_test",
            "No approved requirements, approved designs or accepted gaps in this scope. Approve some first.",
        )
    sources.passages(db, built, project.id, query=" ".join(b.label for b in built[0][:20]), module_ids=module_ids, k=6)
    existing_rows = db.execute(_base(project.id).with_only_columns(TestCase.id, TestCaseVersion.title)
                               .where(TestCase.status != "rejected").limit(2000)).all()  # fmt: skip
    existing = [r.title for r in existing_rows]
    old_ids = [r.id for r in existing_rows]
    max_count = int(p.get("max_count", 20))
    pv = ai_runtime.prompt_version_id(db, prompt.TASK, prompt.VERSION, prompt.TEMPLATE_HASH)
    db.commit()
    report("Writing test cases", 20)
    request = LLMRequest(
        system=prompt.SYSTEM,
        user=prompt.render_user(project={"name": project.name, "platform": project.platform,
                                         "domain": project.business_domain}, modules=[m.name for m in modules],
                                test_types=p.get("test_types", []), roles=p.get("roles", []), max_count=max_count,
                                existing=existing, instructions=p.get("instructions"), sources=built[0]),
        schema=prompt.SCHEMA, schema_name="test_case_generation",
        max_output_tokens=get_settings().llm_max_output_tokens,
    )  # fmt: skip
    output, generation_id = ai_runtime.run_structured(
        db, output_model=prompt.TestCaseOutput, request=request, task=prompt.TASK, prompt_version=pv,
        project_id=project.id, job_id=job.id,
        retrieved_chunk_ids=[s.ref["chunk_id"] for s in built[1].values() if s.ref.get("chunk_id")],
    )  # fmt: skip
    well_formed = [c for c in output.test_cases if c.title.strip().startswith(TITLE_PREFIX)]
    bad_format = len(output.test_cases) - len(well_formed)
    result = ground(well_formed, built[1])
    # A case must test something the team approved: citing only a document passage is not enough.
    kept = [g for g in result.kept if any(r["type"] != "document" for r in g.source_refs)]
    unanchored = len(result.kept) - len(kept)

    report("Checking for duplicates", 80)
    embedder = ai_runtime.get_embedder()
    new_vecs = embedder.embed([g.item.title for g in kept]) if kept else []
    old_vecs = embedder.embed(list(existing)) if existing and kept else []
    saved: list[tuple[Any, list[float]]] = []
    created, merged, flagged = [], 0, 0
    suite_id = uuid.UUID(p["suite_id"]) if p.get("suite_id") else None
    for g, vec in zip(kept, new_vecs, strict=True):
        if len(created) >= max_count:
            break
        if any(cosine(vec, s[1]) >= DUPLICATE_THRESHOLD for s in saved):
            merged += 1
            continue
        saved.append((g, vec))
        dup = next((old_ids[i] for i, old in enumerate(old_vecs) if cosine(vec, old) >= DUPLICATE_THRESHOLD), None)
        flagged += dup is not None
        c = g.item
        values = {"module_id": by_name.get((c.module or "").lower()), "title": c.title.strip()[:400],
                  "expected_result": c.expected_result.strip(), "test_type": c.test_type, "priority": c.priority,
                  "user_role": (c.user_role or None) and c.user_role[:120], "preconditions": c.preconditions,
                  "steps": [s for s in c.steps if s.strip()][:30]}  # fmt: skip
        tc = _new_case(db, project.id, job.created_by, suite_id, values, origin="ai", source_refs=g.source_refs,
                       confidence=c.confidence, ai_generation_id=generation_id)  # fmt: skip
        tc.possible_duplicate_of = dup
        created.append(tc.key)
    activity.record(
        db,
        project_id=project.id,
        actor_id=job.created_by,
        action="test_case.generated",
        entity_type="job",
        entity_id=job.id,
        summary=f"AI wrote {len(created)} draft test case(s)",
    )
    return {"created": len(created), "keys": created, "discarded_uncited": result.discarded_uncited,
            "discarded_format": bad_format, "discarded_unanchored": unanchored, "merged_duplicates": merged,
            "possible_duplicates": flagged, "sources": len(built[0])}  # fmt: skip
