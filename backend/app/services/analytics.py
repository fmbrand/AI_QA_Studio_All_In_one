"""Project QA analytics, computed only from stored data. Filters: module, date range (by creation date), status."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AutomationResult,
    AutomationRun,
    BugReport,
    Gap,
    Module,
    Requirement,
    RequirementVersion,
    TestCase,
    TestCaseVersion,
)
from app.models.qa import PRIORITIES, SEVERITIES
from app.services import traceability

MAX_DAYS = 366


def _range(start: date | None, end: date | None) -> tuple[datetime, datetime]:
    end_d = end or datetime.now(UTC).date()
    start_d = start or end_d - timedelta(days=29)
    if start_d > end_d:
        start_d, end_d = end_d, start_d
    start_d = max(start_d, end_d - timedelta(days=MAX_DAYS))
    return datetime.combine(start_d, time.min, UTC), datetime.combine(end_d + timedelta(days=1), time.min, UTC)


def project(
    db: Session,
    project_id: uuid.UUID,
    *,
    module_id: uuid.UUID | None,
    start: date | None,
    end: date | None,
    status: str | None,
) -> dict[str, Any]:
    since, until = _range(start, end)

    def in_range(col: Any) -> Any:
        return (col >= since) & (col < until)

    reqs = db.execute(
        select(Requirement.id, Requirement.status, RequirementVersion.module_id)
        .join(RequirementVersion, RequirementVersion.id == Requirement.current_version_id)
        .where(Requirement.project_id == project_id, Requirement.deleted_at.is_(None))
    ).all()
    cases = db.execute(
        select(TestCase.id, TestCase.status, TestCaseVersion.module_id, TestCase.created_at)
        .join(TestCaseVersion, TestCaseVersion.id == TestCase.current_version_id)
        .where(TestCase.project_id == project_id, TestCase.deleted_at.is_(None))
    ).all()
    gaps = db.execute(
        select(Gap.status, Gap.priority, Gap.module_id, Gap.created_at).where(
            Gap.project_id == project_id, Gap.deleted_at.is_(None)
        )
    ).all()
    bugs = db.execute(
        select(BugReport.severity, BugReport.status, BugReport.module_id, BugReport.created_at).where(
            BugReport.project_id == project_id, BugReport.deleted_at.is_(None)
        )
    ).all()

    def keep(module: uuid.UUID | None, st: str | None, created: datetime | None = None) -> bool:
        return (
            (not module_id or module == module_id)
            and (not status or st == status)
            and (created is None or since <= created < until)
        )

    reqs_f = [r for r in reqs if keep(r.module_id, r.status)]
    cases_f = [c for c in cases if keep(c.module_id, c.status, c.created_at)]
    gaps_f = [g for g in gaps if keep(g.module_id, g.status, g.created_at)]
    bugs_f = [b for b in bugs if keep(b.module_id, b.status, b.created_at)]
    covered = traceability.coverage_by_requirement(db, project_id)
    approved_reqs = [r for r in reqs_f if r.status == "approved"]
    covered_n = sum(1 for r in approved_reqs if covered.get(r.id))

    run_stmt = select(AutomationRun).where(AutomationRun.project_id == project_id, in_range(AutomationRun.created_at))
    runs = list(db.execute(run_stmt).scalars())
    if module_id:  # a run counts for a module when one of its results automates a test case of that module
        module_cases = {c.id for c in cases if c.module_id == module_id}
        run_ids = (
            set(
                db.execute(
                    select(AutomationResult.run_id).where(AutomationResult.test_case_id.in_(module_cases))
                ).scalars()
            )
            if module_cases
            else set()
        )
        runs = [r for r in runs if r.id in run_ids]
    finished = [r for r in runs if r.status in ("passed", "failed", "error")]
    passed = sum(1 for r in finished if r.status == "passed")

    days = [(since + timedelta(days=i)).date() for i in range((until - since).days)]
    trend = {d: {"date": d.isoformat(), "passed": 0, "failed": 0, "error": 0} for d in days}
    for r in finished:
        trend[r.created_at.astimezone(UTC).date()][r.status] += 1
    modules = dict(db.execute(select(Module.id, Module.name).where(Module.project_id == project_id)).all())
    by_module = []
    for mid, name in sorted(modules.items(), key=lambda m: m[1].lower()):
        if module_id and mid != module_id:
            continue
        m_reqs = [r for r in approved_reqs if r.module_id == mid]
        by_module.append(
            {
                "module_id": mid,
                "module": name,
                "approved_requirements": len(m_reqs),
                "covered_requirements": sum(1 for r in m_reqs if covered.get(r.id)),
                "test_cases": sum(1 for c in cases_f if c.module_id == mid),
            }
        )
    return {
        "range": {"from": since.date().isoformat(), "to": (until - timedelta(days=1)).date().isoformat()},
        "totals": {
            "requirements": len(reqs_f),
            "approved_requirements": len(approved_reqs),
            "gaps": len(gaps_f),
            "open_gaps": sum(1 for g in gaps_f if g.status in ("open", "under_review")),
            "test_cases": len(cases_f),
            "approved_test_cases": sum(1 for c in cases_f if c.status == "approved"),
            "coverage_pct": round(100 * covered_n / len(approved_reqs)) if approved_reqs else None,
            "covered_requirements": covered_n,
            "bug_reports": len(bugs_f),
            "automation_runs": len(runs),
            "pass_rate_pct": round(100 * passed / len(finished)) if finished else None,
        },
        "bug_severity": [{"severity": s, "count": sum(1 for b in bugs_f if b.severity == s)} for s in SEVERITIES]
        + [{"severity": "unset", "count": sum(1 for b in bugs_f if b.severity is None)}],
        "gap_priority": [
            {
                "priority": p,
                "total": sum(1 for g in gaps_f if g.priority == p),
                "open": sum(1 for g in gaps_f if g.priority == p and g.status in ("open", "under_review")),
            }
            for p in PRIORITIES
        ],
        "module_coverage": by_module,
        "execution_trend": list(trend.values()),
    }
