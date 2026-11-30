"""Traceability: Requirements → design components → gaps → test cases → bugs → automation scripts → runs.

Links are read from what each artifact already records (citations, test case ids, run results) instead of a
separate link table, so they cannot drift from the artifacts. A test case is "outdated" for a requirement when
it cites an older requirement version and nobody has confirmed it is still valid.

shortcut: builds the index in Python per request; fine to a few thousand artifacts per project, move to SQL
(JSONB containment with GIN indexes) or a materialised link table if projects grow past that."""

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.models import (
    AutomationRun,
    AutomationScript,
    BugReport,
    Gap,
    ImpactAnalysis,
    Requirement,
    RequirementVersion,
    TestCase,
    TestCaseVersion,
)


def _req_refs(refs: list[dict[str, Any]]) -> dict[str, int]:
    """requirement id → cited version, from a list of source refs."""
    out: dict[str, int] = {}
    for r in refs or []:
        if r.get("type") == "requirement" and r.get("requirement_id"):
            out[r["requirement_id"]] = max(out.get(r["requirement_id"], 0), int(r.get("version") or 0))
    return out


def confirmed_valid(db: Session, project_id: uuid.UUID) -> set[tuple[str, str, int]]:
    """(test case id, requirement id, version) a reviewer kept as still valid in an impact analysis."""
    out = set()
    for a in db.execute(select(ImpactAnalysis).where(ImpactAnalysis.project_id == project_id)).scalars():
        for s in a.suggestions:
            if s["kind"] == "review" and s.get("decision") == "keep":
                out.add((s["test_case_id"], str(a.requirement_id), a.to_version))
    return out


def index(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
    reqs = db.execute(
        select(Requirement, RequirementVersion)
        .join(RequirementVersion, RequirementVersion.id == Requirement.current_version_id)
        .where(Requirement.project_id == project_id, Requirement.deleted_at.is_(None))
        .order_by(Requirement.key)
    ).all()
    cases = db.execute(
        select(TestCase, TestCaseVersion)
        .join(TestCaseVersion, TestCaseVersion.id == TestCase.current_version_id)
        .where(TestCase.project_id == project_id, TestCase.deleted_at.is_(None))
    ).all()
    gaps = db.execute(select(Gap).where(Gap.project_id == project_id, Gap.deleted_at.is_(None))).scalars().all()
    bugs = (
        db.execute(select(BugReport).where(BugReport.project_id == project_id, BugReport.deleted_at.is_(None)))
        .scalars()
        .all()
    )
    scripts = (
        db.execute(
            select(AutomationScript).where(
                AutomationScript.project_id == project_id, AutomationScript.deleted_at.is_(None)
            )
        )
        .scalars()
        .all()
    )
    last_run: dict[uuid.UUID, AutomationRun] = {}
    for run in db.execute(
        select(AutomationRun).where(AutomationRun.project_id == project_id).order_by(AutomationRun.created_at)
    ).scalars():
        last_run[run.script_id] = run
    return {
        "reqs": reqs,
        "cases": cases,
        "gaps": gaps,
        "bugs": bugs,
        "scripts": scripts,
        "last_run": last_run,
        "valid": confirmed_valid(db, project_id),
    }


def _trace(ix: dict[str, Any], req: Requirement, current: RequirementVersion) -> dict[str, Any]:
    rid = str(req.id)
    cases, designs = [], {}
    for tc, v in ix["cases"]:
        cited = _req_refs(v.source_refs).get(rid)
        if cited is None:
            continue
        outdated = cited < req.current_version_no and (str(tc.id), rid, req.current_version_no) not in ix["valid"]
        cases.append(
            {
                "id": tc.id,
                "key": tc.key,
                "title": v.title,
                "status": tc.status,
                "cited_version": cited,
                "outdated": outdated,
            }
        )
        for r in v.source_refs:
            if r.get("type") == "design":
                designs[r["component_id"]] = {
                    "screen_id": r["screen_id"],
                    "screen": r.get("screen", ""),
                    "component": r.get("component", ""),
                }
    case_ids = {str(c["id"]) for c in cases}
    case_keys = {c["key"] for c in cases}
    gaps = [
        {"id": g.id, "key": g.key, "title": g.title, "status": g.status, "priority": g.priority}
        for g in ix["gaps"]
        if rid in _req_refs(g.evidence)
    ]
    for g in ix["gaps"]:
        if rid in _req_refs(g.evidence):
            for r in g.evidence:
                if r.get("type") == "design":
                    designs[r["component_id"]] = {
                        "screen_id": r["screen_id"],
                        "screen": r.get("screen", ""),
                        "component": r.get("component", ""),
                    }
    bugs = [
        {"id": b.id, "key": b.key, "title": b.title, "status": b.status, "severity": b.severity}
        for b in ix["bugs"]
        if rid in _req_refs(b.source_refs)
        or any(r.get("type") == "test_case" and r.get("key") in case_keys for r in b.source_refs)
    ]
    scripts = []
    for s in ix["scripts"]:
        if case_ids & set(s.test_case_ids):
            run = ix["last_run"].get(s.id)
            scripts.append(
                {
                    "id": s.id,
                    "key": s.key,
                    "name": s.name,
                    "status": s.status,
                    "last_run": {"key": run.key, "status": run.status, "at": run.created_at} if run else None,
                }
            )
    return {
        "id": req.id,
        "key": req.key,
        "title": current.title,
        "status": req.status,
        "module_id": current.module_id,
        "version": req.current_version_no,
        "designs": list(designs.values()),
        "gaps": gaps,
        "test_cases": cases,
        "approved_test_cases": sum(1 for c in cases if c["status"] == "approved"),
        "outdated_test_cases": sum(1 for c in cases if c["outdated"]),
        "bugs": bugs,
        "scripts": scripts,
    }


def matrix(
    db: Session, project_id: uuid.UUID, module_id: uuid.UUID | None, status: str | None, only_uncovered: bool
) -> dict[str, Any]:
    ix = index(db, project_id)
    rows = []
    for req, current in ix["reqs"]:
        if (module_id and current.module_id != module_id) or (status and req.status != status):
            continue
        row = _trace(ix, req, current)
        if only_uncovered and row["approved_test_cases"]:
            continue
        rows.append(row)
    approved = [r for r in rows if r["status"] == "approved"]
    return {
        "rows": rows,
        "summary": {
            "requirements": len(rows),
            "approved": len(approved),
            "covered": sum(1 for r in approved if r["approved_test_cases"]),
            "with_outdated_tests": sum(1 for r in rows if r["outdated_test_cases"]),
            "automated": sum(1 for r in rows if any(s["status"] == "approved" for s in r["scripts"])),
        },
    }


def requirement_trace(db: Session, project_id: uuid.UUID, requirement_id: uuid.UUID) -> dict[str, Any]:
    ix = index(db, project_id)
    for req, current in ix["reqs"]:
        if req.id == requirement_id:
            return _trace(ix, req, current)
    raise not_found("Requirement")


def coverage_by_requirement(db: Session, project_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """Approved test cases per approved requirement (for analytics)."""
    ix = index(db, project_id)
    out: dict[uuid.UUID, int] = defaultdict(int)
    approved = {str(r.id): r.id for r, _ in ix["reqs"] if r.status == "approved"}
    for tc, v in ix["cases"]:
        if tc.status != "approved":
            continue
        for rid in _req_refs(v.source_refs):
            if rid in approved:
                out[approved[rid]] += 1
    return out
