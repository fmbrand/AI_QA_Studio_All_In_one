"""Job handlers: document indexing and AI requirement extraction."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import DocumentVersion, Job
from app.services import automation, bugs, context, designs, explore, gaps, impact, requirements, runs, test_cases
from app.worker.runner import JobError, Report, handler


def _version(db: Session, job: Job) -> DocumentVersion:
    try:
        version_id = uuid.UUID(job.input["document_version_id"])
    except (KeyError, ValueError) as exc:
        raise JobError("Job input is missing the document version") from exc
    version = db.get(DocumentVersion, version_id)
    if version is None:
        raise JobError("The document version no longer exists")
    return version


@handler("document_ingest")
def ingest_document(db: Session, job: Job, report: Report) -> dict[str, Any]:
    """Parse the file (with OCR where available), split it into passages, embed and index them."""
    version = _version(db, job)
    version.processing_status = "processing"
    try:
        result = context.index_version(db, version, report)
    except ValueError as exc:  # unreadable or malformed file
        raise JobError(f"The file could not be read: {exc}") from exc
    version.processing_error = None
    # "processed" = text is searchable; "stored" = kept, but nothing could be read from it.
    version.processing_status = "processed" if result.chunk_count else "stored"
    return {"extracted": result.chunk_count > 0, "char_count": result.char_count, "chunks": result.chunk_count,
            "warnings": result.warnings}  # fmt: skip


def _mark_failed(db: Session, job: Job) -> None:
    try:
        version = db.get(DocumentVersion, uuid.UUID(job.input["document_version_id"]))
    except (KeyError, ValueError):
        return
    if version is not None:
        version.processing_status = "failed"
        version.processing_error = job.error


ingest_document.on_failure = _mark_failed  # type: ignore[attr-defined]


@handler(requirements.EXTRACTION_JOB)
def extract_requirements(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return requirements.run_extraction(db, job, report)


# ---- Phase 3 ------------------------------------------------------------------------------------


def _fail_screens(db: Session, job: Job) -> None:
    """A failed analysis job must not leave screens stuck in 'analyzing'."""
    from sqlalchemy import update

    from app.models import DesignScreen

    stmt = update(DesignScreen).where(DesignScreen.project_id == job.project_id, DesignScreen.status == "analyzing")
    if job.input.get("screen_ids"):
        stmt = stmt.where(DesignScreen.id.in_([uuid.UUID(s) for s in job.input["screen_ids"]]))
    elif job.input.get("figma_file_id"):
        stmt = stmt.where(DesignScreen.figma_file_id == uuid.UUID(job.input["figma_file_id"]))
    db.execute(stmt.values(status="failed", error=job.error))


@handler(designs.ANALYSIS_JOB)
def analyze_designs(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return designs.run_analysis(db, job, report)


@handler(designs.IMPORT_JOB)
def import_designs(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return designs.run_import(db, job, report)


@handler(gaps.JOB)
def analyze_gaps(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return gaps.run(db, job, report)


@handler(test_cases.JOB)
def generate_test_cases(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return test_cases.run_generation(db, job, report)


@handler(bugs.JOB)
def generate_bug(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return bugs.run(db, job, report)


analyze_designs.on_failure = _fail_screens  # type: ignore[attr-defined]
import_designs.on_failure = _fail_screens  # type: ignore[attr-defined]
generate_bug.on_failure = bugs.mark_failed  # type: ignore[attr-defined]


# ---- Phase 4 ------------------------------------------------------------------------------------


@handler(automation.GEN_JOB)
def generate_scripts(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return automation.run_generation(db, job, report)


@handler(automation.EXPLAIN_JOB)
def explain_script(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return automation.run_explanation(db, job, report)


@handler(runs.JOB)
def run_automation(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return runs.execute(db, job, report)


@handler(runs.ANALYSIS_JOB)
def analyze_failure(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return runs.analyze(db, job, report)


@handler(explore.JOB)
def explore_app(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return explore.execute(db, job, report)


run_automation.on_failure = runs.mark_failed  # type: ignore[attr-defined]
explore_app.on_failure = explore.mark_failed  # type: ignore[attr-defined]


# ---- Phase 5 ------------------------------------------------------------------------------------


@handler(impact.JOB)
def suggest_impact(db: Session, job: Job, report: Report) -> dict[str, Any]:
    return impact.run_suggestions(db, job, report)


suggest_impact.on_failure = impact.mark_failed  # type: ignore[attr-defined]
