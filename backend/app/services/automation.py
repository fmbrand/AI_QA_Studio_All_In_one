"""Automation scripts: Playwright suites generated from approved test cases, edited into versions, and approved
by a person before anything runs. Generation and explanation call the model; the rest works without one."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.llm.base import LLMRequest
from ai_engine.prompts import automation as prompt
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.models import (
    AutomationScript,
    AutomationScriptVersion,
    DesignComponent,
    DesignScreen,
    ExploreSession,
    Job,
    Module,
    Project,
    TestCase,
    TestCaseVersion,
    User,
)
from app.repositories.access import ProjectAccess
from app.services import activity, ai_runtime, environments, jobs, script_safety
from app.services.keys import next_key
from app.services.projects import ensure_active, require_version

GEN_JOB = "automation_generation"
EXPLAIN_JOB = "automation_explanation"


# ---- reading ------------------------------------------------------------------------------------


def _case_index(db: Session, project_id: uuid.UUID, ids: list[str]) -> dict[str, TestCase]:
    if not ids:
        return {}
    rows = db.execute(
        select(TestCase).where(TestCase.project_id == project_id, TestCase.id.in_([uuid.UUID(i) for i in ids]))
    ).scalars()
    return {str(tc.id): tc for tc in rows}


def _version_out(v: AutomationScriptVersion, with_files: bool) -> dict[str, Any]:
    out = {
        c: getattr(v, c)
        for c in (
            "id",
            "version",
            "violations",
            "assumptions",
            "explanation",
            "origin",
            "change_reason",
            "test_case_versions",
            "created_at",
        )
    }
    if with_files:
        out["files"] = v.files
    return out


def script_out(db: Session, s: AutomationScript, detail: bool = False) -> dict[str, Any]:
    current = db.get(AutomationScriptVersion, s.current_version_id)
    assert current is not None
    approved = db.get(AutomationScriptVersion, s.approved_version_id) if s.approved_version_id else None
    cases = _case_index(db, s.project_id, s.test_case_ids)
    covered = script_safety.covered_keys(current.files)
    out = {
        "id": s.id,
        "project_id": s.project_id,
        "key": s.key,
        "name": s.name,
        "status": s.status,
        "current_version_no": s.current_version_no,
        "approved_version_no": approved.version if approved else None,
        "test_cases": [{"id": i, "key": cases[i].key} for i in s.test_case_ids if i in cases],
        "uncovered": sorted(tc.key for tc in cases.values() if tc.key not in covered),
        "violation_count": len(current.violations),
        "rejection_reason": s.rejection_reason,
        "created_at": s.created_at,
        "updated_at": s.updated_at,
    }
    if detail:
        out["current"] = _version_out(current, with_files=True)
        versions = db.execute(
            select(AutomationScriptVersion)
            .where(AutomationScriptVersion.script_id == s.id)
            .order_by(AutomationScriptVersion.version.desc())
        ).scalars()
        out["versions"] = [_version_out(v, with_files=False) for v in versions]
        out["tests"] = [{"file": f, "title": t} for f, t in script_safety.test_titles(current.files)]
    return out


def get_script(db: Session, project_id: uuid.UUID, script_id: uuid.UUID) -> AutomationScript:
    s = db.get(AutomationScript, script_id)
    if s is None or s.project_id != project_id or s.deleted_at is not None:
        raise not_found("Automation script")
    return s


def list_scripts(db: Session, project_id: uuid.UUID, status: str | None) -> list[dict[str, Any]]:
    stmt = select(AutomationScript).where(
        AutomationScript.project_id == project_id, AutomationScript.deleted_at.is_(None)
    )
    if status:
        stmt = stmt.where(AutomationScript.status == status)
    return [script_out(db, s) for s in db.execute(stmt.order_by(AutomationScript.created_at.desc())).scalars()]


# ---- writing ------------------------------------------------------------------------------------


def _clean_files(files: list[dict[str, str]]) -> list[dict[str, str]]:
    return [{"path": f["path"].strip().lstrip("./"), "content": f["content"].replace("\r\n", "\n")} for f in files]


def _approved_cases(db: Session, project_id: uuid.UUID, ids: list[uuid.UUID]) -> list[tuple[TestCase, TestCaseVersion]]:
    if not ids:
        raise AppError(422, "no_test_cases", "Select at least one approved test case")
    rows = db.execute(
        select(TestCase, TestCaseVersion)
        .join(TestCaseVersion, TestCaseVersion.id == TestCase.approved_version_id)
        .where(TestCase.project_id == project_id, TestCase.id.in_(ids), TestCase.deleted_at.is_(None))
        .order_by(TestCase.key)
    ).all()
    found = {tc.id for tc, _ in rows}
    missing = [str(i) for i in ids if i not in found]
    if missing:
        raise AppError(422, "test_case_not_approved", "Only approved test cases can be automated; approve them first")
    return [(tc, v) for tc, v in rows]


def _new_script(
    db: Session,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    name: str,
    case_ids: list[str],
    files: list[dict[str, str]],
    origin: str,
    **extra: Any,
) -> AutomationScript:
    s = AutomationScript(
        project_id=project_id,
        key=next_key(db, project_id, "automation"),
        name=name[:200],
        test_case_ids=case_ids,
        created_by=user_id,
    )
    db.add(s)
    db.flush()
    v = AutomationScriptVersion(
        script_id=s.id,
        project_id=project_id,
        version=1,
        files=files,
        violations=script_safety.check(files),
        origin=origin,
        created_by=user_id,
        **extra,
    )
    db.add(v)
    db.flush()
    s.current_version_id = v.id
    return s


def create_manual(db: Session, access: ProjectAccess, user: User, data: dict[str, Any]) -> AutomationScript:
    ensure_active(access)
    pairs = _approved_cases(db, access.project_id, data["test_case_ids"]) if data["test_case_ids"] else []
    files = _clean_files(data["files"])
    s = _new_script(
        db,
        access.project_id,
        user.id,
        data["name"],
        [str(tc.id) for tc, _ in pairs],
        files,
        "manual",
        test_case_versions={tc.key: v.version for tc, v in pairs},
    )
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="automation.created",
        entity_type="automation_script",
        entity_id=s.id,
        summary=f"Added script {s.key}",
    )
    return s


def update(
    db: Session, access: ProjectAccess, user: User, script_id: uuid.UUID, data: dict[str, Any], if_match: str | None
) -> AutomationScript:
    """Edits never overwrite: they make a new version, and an approved script needs approving again."""
    ensure_active(access)
    s = get_script(db, access.project_id, script_id)
    require_version(s.current_version_no, if_match)
    current = db.get(AutomationScriptVersion, s.current_version_id)
    assert current is not None
    if data.get("name"):
        s.name = data["name"][:200]
    files = _clean_files(data["files"]) if data.get("files") is not None else None
    if files is None or files == current.files:
        if not data.get("name"):
            raise AppError(409, "no_change", "Nothing changed")
        return s
    v = AutomationScriptVersion(
        script_id=s.id,
        project_id=s.project_id,
        version=s.current_version_no + 1,
        files=files,
        violations=script_safety.check(files),
        assumptions=current.assumptions,
        test_case_versions=current.test_case_versions,
        origin="edit",
        change_reason=data.get("change_reason"),
        created_by=user.id,
    )
    db.add(v)
    db.flush()
    was_approved = s.status == "approved"
    s.current_version_id, s.current_version_no, s.status, s.rejection_reason = v.id, v.version, "draft", None
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="automation.updated",
        entity_type="automation_script",
        entity_id=s.id,
        summary=f"Edited {s.key} (v{v.version})" + (" — needs re-approval" if was_approved else ""),
    )
    return s


def set_status(
    db: Session,
    access: ProjectAccess,
    user: User,
    script_id: uuid.UUID,
    status: str,
    if_match: str | None,
    reason: str | None = None,
) -> AutomationScript:
    ensure_active(access)
    s = get_script(db, access.project_id, script_id)
    require_version(s.current_version_no, if_match)
    if s.status == status:
        raise AppError(409, "no_change", f"{s.key} is already {status}")
    current = db.get(AutomationScriptVersion, s.current_version_id)
    assert current is not None
    if status == "approved" and current.violations:
        raise AppError(
            409,
            "script_unsafe",
            f"Fix the {len(current.violations)} safety issue(s) in this version before approving it",
        )
    s.status, s.reviewed_by, s.reviewed_at = status, user.id, datetime.now(UTC)
    if status == "approved":
        s.approved_version_id = current.id
    s.rejection_reason = reason if status == "rejected" else None
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action=f"automation.{status}",
        entity_type="automation_script",
        entity_id=s.id,
        summary=f"{status.title()} {s.key} v{s.current_version_no}",
    )
    return s


def delete(db: Session, access: ProjectAccess, user: User, script_id: uuid.UUID) -> None:
    ensure_active(access)
    s = get_script(db, access.project_id, script_id)
    s.deleted_at = datetime.now(UTC)
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="automation.deleted",
        entity_type="automation_script",
        entity_id=s.id,
        summary=f"Deleted {s.key}",
    )


# ---- AI: generation -----------------------------------------------------------------------------


def _existing_job(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, kind: str, key: str | None) -> Job | None:
    if not key:
        return None
    return (
        db.execute(
            select(Job).where(
                Job.project_id == project_id,
                Job.kind == kind,
                Job.created_by == user_id,
                Job.input["idempotency_key"].astext == key,
            )
        )
        .scalars()
        .first()
    )


def start_generation(
    db: Session, access: ProjectAccess, user: User, data: dict[str, Any], idempotency_key: str | None
) -> Job:
    ensure_active(access)
    if not ai_runtime.llm_configured(user.id):
        raise ai_runtime.not_configured()
    _approved_cases(db, access.project_id, data["test_case_ids"])
    if data.get("environment_id"):
        environments.get_env(db, access.project_id, data["environment_id"])
    if existing := _existing_job(db, access.project_id, user.id, GEN_JOB, idempotency_key):
        return existing
    payload = {
        "test_case_ids": [str(i) for i in data["test_case_ids"]],
        "name": data.get("name"),
        "environment_id": str(data["environment_id"]) if data.get("environment_id") else None,
        "instructions": data.get("instructions"),
        "idempotency_key": idempotency_key,
    }
    return jobs.enqueue(db, GEN_JOB, project_id=access.project_id, created_by=user.id, payload=payload)


def _screens(db: Session, project_id: uuid.UUID, module_ids: set[uuid.UUID]) -> list[dict[str, Any]]:
    stmt = (
        select(DesignScreen, DesignComponent)
        .join(DesignComponent, DesignComponent.screen_id == DesignScreen.id)
        .where(
            DesignScreen.project_id == project_id, DesignScreen.status == "approved", DesignScreen.deleted_at.is_(None)
        )
        .order_by(DesignScreen.position, DesignComponent.position)
        .limit(300)
    )
    if module_ids:
        stmt = stmt.where(DesignScreen.module_id.in_(module_ids))
    screens: dict[str, dict[str, Any]] = {}
    for screen, c in db.execute(stmt).all():
        entry = screens.setdefault(screen.name, {"screen": screen.name, "components": []})
        entry["components"].append(
            {
                "name": c.name,
                "type": c.type,
                "basis": c.basis,
                "expected_behavior": c.expected_behavior,
                "validations": c.validations,
            }
        )
    return list(screens.values())


def _explored(db: Session, project_id: uuid.UUID, environment_id: uuid.UUID | None) -> list[dict[str, Any]]:
    stmt = select(ExploreSession).where(ExploreSession.project_id == project_id, ExploreSession.status == "completed")
    if environment_id:
        stmt = stmt.where(ExploreSession.environment_id == environment_id)
    found: list[dict[str, Any]] = []
    for sess in db.execute(stmt.order_by(ExploreSession.created_at.desc()).limit(5)).scalars():
        found += sess.findings
    return found[:150]


def run_generation(db: Session, job: Job, report: Any) -> dict[str, Any]:
    project = db.get(Project, job.project_id)
    assert project is not None
    pairs = _approved_cases(db, project.id, [uuid.UUID(i) for i in job.input["test_case_ids"]])
    modules = dict(db.execute(select(Module.id, Module.name).where(Module.project_id == project.id)).all())
    env_info: dict[str, Any] = {"base_url": "(configured by the runner)", "secrets": []}
    env_id = uuid.UUID(job.input["environment_id"]) if job.input.get("environment_id") else None
    if env_id:
        env = environments.get_env(db, project.id, env_id)
        env_info = {"name": env.name, "base_url": env.base_url, "secrets": env.secret_names}
    cases = [
        {
            "key": tc.key,
            "module": modules.get(v.module_id),
            "title": v.title,
            "expected_result": v.expected_result,
            "preconditions": v.preconditions,
            "steps": v.steps,
            "user_role": v.user_role,
            "test_type": v.test_type,
            "priority": v.priority,
        }
        for tc, v in pairs
    ]
    pv = ai_runtime.prompt_version_id(db, prompt.GEN_TASK, prompt.GEN_VERSION, prompt.GEN_TEMPLATE_HASH)
    db.commit()
    report("Writing Playwright scripts", 30)
    request = LLMRequest(
        system=prompt.GEN_SYSTEM,
        user=prompt.render_generation(
            project={"name": project.name, "platform": project.platform, "url": project.application_url},
            environment=env_info,
            test_cases=cases,
            screens=_screens(db, project.id, {v.module_id for _, v in pairs if v.module_id}),
            explored=_explored(db, project.id, env_id),
            instructions=job.input.get("instructions"),
        ),
        schema=prompt.GEN_SCHEMA,
        schema_name="playwright_suite",
        max_output_tokens=max(get_settings().llm_max_output_tokens, 32000),
    )
    out, generation_id = ai_runtime.run_structured(
        db,
        output_model=prompt.GeneratedSuite,
        request=request,
        task=prompt.GEN_TASK,
        prompt_version=pv,
        project_id=project.id,
        job_id=job.id,
        retrieved_chunk_ids=[],
    )
    files = _clean_files([f.model_dump() for f in out.files])
    if not files:
        raise AppError(502, "empty_suite", "The model returned no files")
    report("Checking the scripts", 85)
    name = job.input.get("name") or (f"{pairs[0][0].key} – {pairs[-1][0].key}" if len(pairs) > 1 else pairs[0][1].title)
    s = _new_script(
        db,
        project.id,
        job.created_by,
        name,
        [str(tc.id) for tc, _ in pairs],
        files,
        "ai",
        assumptions=out.assumptions,
        ai_generation_id=generation_id,
        test_case_versions={tc.key: v.version for tc, v in pairs},
    )
    current = db.get(AutomationScriptVersion, s.current_version_id)
    assert current is not None
    activity.record(
        db,
        project_id=project.id,
        actor_id=job.created_by,
        action="automation.generated",
        entity_type="automation_script",
        entity_id=s.id,
        summary=f"AI wrote {s.key} for {len(pairs)} test case(s)",
    )
    covered = script_safety.covered_keys(files)
    return {
        "script_id": str(s.id),
        "key": s.key,
        "files": len(files),
        "violations": len(current.violations),
        "uncovered": sorted(tc.key for tc, _ in pairs if tc.key not in covered),
    }


# ---- AI: explanation ----------------------------------------------------------------------------


def start_explanation(db: Session, access: ProjectAccess, user: User, script_id: uuid.UUID) -> Job:
    ensure_active(access)
    if not ai_runtime.llm_configured(user.id):
        raise ai_runtime.not_configured()
    s = get_script(db, access.project_id, script_id)
    return jobs.enqueue(
        db,
        EXPLAIN_JOB,
        project_id=access.project_id,
        created_by=user.id,
        payload={"script_id": str(s.id), "version_id": str(s.current_version_id)},
    )


def run_explanation(db: Session, job: Job, report: Any) -> dict[str, Any]:
    v = db.get(AutomationScriptVersion, uuid.UUID(job.input["version_id"]))
    if v is None:
        raise AppError(404, "not_found", "The script version no longer exists")
    pv = ai_runtime.prompt_version_id(db, prompt.EXPLAIN_TASK, prompt.EXPLAIN_VERSION, prompt.EXPLAIN_TEMPLATE_HASH)
    db.commit()
    report("Reading the scripts", 30)
    request = LLMRequest(
        system=prompt.EXPLAIN_SYSTEM,
        user=prompt.render_files(v.files) + "\n\nExplain this suite.",
        schema=prompt.EXPLAIN_SCHEMA,
        schema_name="script_explanation",
        max_output_tokens=get_settings().llm_max_output_tokens,
    )
    out, _ = ai_runtime.run_structured(
        db,
        output_model=prompt.Explanation,
        request=request,
        task=prompt.EXPLAIN_TASK,
        prompt_version=pv,
        project_id=v.project_id,
        job_id=job.id,
        retrieved_chunk_ids=[],
    )
    v.explanation = out.model_dump()  # annotation of an immutable version, not a change to its code
    return {"script_id": job.input["script_id"], "version": v.version}
