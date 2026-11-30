"""Automation runs: execute an approved script version in the sandbox, store results and artifacts, analyse
failures with the model, turn a failure into a draft bug, and produce the run report."""

import io
import json
import re
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.grounding import locate
from ai_engine.llm.base import LLMRequest
from ai_engine.prompts import automation as prompt
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.core.ids import uuid7
from app.integrations import sandbox
from app.integrations.storage import get_storage
from app.models import (
    Attachment,
    AutomationResult,
    AutomationRun,
    AutomationScript,
    AutomationScriptVersion,
    BugReport,
    Job,
    TestCase,
    TestCaseVersion,
    TestEnvironment,
    User,
)
from app.repositories.access import ProjectAccess
from app.services import activity, ai_runtime, environments, jobs
from app.services.automation import get_script
from app.services.designs import model_image
from app.services.keys import next_key
from app.services.projects import ensure_active

JOB = "automation_run"
ANALYSIS_JOB = "automation_failure_analysis"
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
KEY_RE = re.compile(r"^(TC_\d+)\b")
ARTIFACT_TYPES = {
    ".png": "image/png",
    ".jpeg": "image/jpeg",
    ".zip": "application/zip",
    ".webm": "video/webm",
    ".md": "text/markdown",
}
MAX_ARTIFACT_BYTES = 100 * 1024 * 1024
FAILED = ("failed", "timedOut", "interrupted")


# ---- starting -----------------------------------------------------------------------------------


def start(
    db: Session, access: ProjectAccess, user: User, script_id: uuid.UUID, environment_id: uuid.UUID
) -> AutomationRun:
    ensure_active(access)
    if not sandbox.configured():
        raise sandbox.not_configured()
    script = get_script(db, access.project_id, script_id)
    if script.approved_version_id is None:
        raise AppError(409, "script_not_approved", "Approve the script before running it")
    env = environments.get_env(db, access.project_id, environment_id)
    environments.require_authorized(env)
    run = AutomationRun(
        project_id=access.project_id,
        key=next_key(db, access.project_id, "run"),
        script_id=script.id,
        script_version_id=script.approved_version_id,
        environment_id=env.id,
        triggered_by=user.id,
    )
    db.add(run)
    db.flush()
    job = jobs.enqueue(db, JOB, project_id=access.project_id, created_by=user.id, payload={"run_id": str(run.id)})
    run.job_id = job.id
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="automation.run_started",
        entity_type="automation_run",
        entity_id=run.id,
        summary=f"Started {run.key}: {script.key} on {env.name}",
    )
    return run


# ---- executing (worker) -------------------------------------------------------------------------


def _walk(suite: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    out = [(spec, test) for spec in suite.get("specs", []) for test in spec.get("tests", [])]
    for child in suite.get("suites", []):
        out += _walk(child)
    return out


def parse_report(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten Playwright's JSON report into one row per test (its last attempt)."""
    rows = []
    for spec, test in [pair for suite in report.get("suites", []) for pair in _walk(suite)]:
        results = test.get("results") or [{}]
        last = results[-1]
        status = last.get("status") or ("skipped" if test.get("status") == "skipped" else "failed")
        if test.get("status") == "flaky":
            status = "flaky"
        errors = last.get("errors") or ([last["error"]] if last.get("error") else [])
        message = "\n\n".join(ANSI.sub("", e.get("message", "")) for e in errors).strip() or None
        stack = "\n\n".join(ANSI.sub("", e.get("stack", "")) for e in errors).strip() or None
        rows.append(
            {
                "title": spec.get("title", ""),
                "file": spec.get("file", ""),
                "status": status,
                "duration_ms": int(last.get("duration", 0)),
                "error_message": message,
                "error_stack": stack,
                "attachments": [a for a in last.get("attachments", []) if a.get("path")],
            }
        )
    return rows


def _redact(text: str, secrets: dict[str, str]) -> str:
    for value in sorted(secrets.values(), key=len, reverse=True):
        if len(value) >= 3:
            text = text.replace(value, "****")
    return text


def _store_artifacts(
    db: Session,
    run: AutomationRun,
    result_id: uuid.UUID,
    attachments: list[dict[str, Any]],
    results_dir: Path,
    user_id: uuid.UUID,
) -> list[dict[str, Any]]:
    stored = []
    for a in attachments:
        # Paths in the report are inside the container; the files were copied out next to the report.
        rel = a["path"].removeprefix("/tmp/pw-artifacts/")  # noqa: S108 - a path inside the container
        path = (results_dir / "artifacts" / rel).resolve()
        ext = path.suffix.lower()
        if not path.is_relative_to(results_dir.resolve()) or not path.is_file() or ext not in ARTIFACT_TYPES:
            continue
        if path.stat().st_size > MAX_ARTIFACT_BYTES:
            continue
        key = f"projects/{run.project_id}/runs/{run.id}/{uuid7()}{ext}"
        with path.open("rb") as fh:
            get_storage().put(key, fh)
        att = Attachment(
            project_id=run.project_id,
            entity_type="automation_result",
            entity_id=result_id,
            filename=path.name,
            content_type=ARTIFACT_TYPES[ext],
            size_bytes=path.stat().st_size,
            storage_key=key,
            created_by=user_id,
        )
        db.add(att)
        db.flush()
        stored.append(
            {
                "id": str(att.id),
                "kind": a.get("name", "file"),
                "name": path.name,
                "content_type": att.content_type,
                "size_bytes": att.size_bytes,
            }
        )
    return stored


def execute(db: Session, job: Job, report: Any) -> dict[str, Any]:
    run = db.get(AutomationRun, uuid.UUID(job.input["run_id"]))
    if run is None:
        raise AppError(404, "not_found", "The run no longer exists")
    if run.status == "cancelled":
        return {"status": "cancelled"}
    version = db.get(AutomationScriptVersion, run.script_version_id)
    env = db.get(TestEnvironment, run.environment_id)
    script = db.get(AutomationScript, run.script_id)
    assert version is not None and env is not None and script is not None
    environments.require_authorized(env)  # authorization may have been revoked while queued
    base_url, hosts, secrets = environments.runtime(env)
    capture = environments.CAPTURE_DEFAULTS | env.capture
    run.status, run.started_at, run.error = "running", datetime.now(UTC), None
    db.commit()
    report("Running in the sandbox", 10)
    s = get_settings()
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="aiqa-run-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        for f in version.files:
            target = (work / f["path"]).resolve()
            if not target.is_relative_to(work.resolve()):
                raise AppError(422, "bad_path", f"{f['path']} points outside the suite")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f["content"], encoding="utf-8")
        env_vars = {
            "E2E_BASE_URL": base_url,
            "E2E_ALLOWED_HOSTS": ",".join(hosts),
            "E2E_SCREENSHOT": capture["screenshot"],
            "E2E_TRACE": capture["trace"],
            "E2E_VIDEO": capture["video"],
        } | secrets
        result = sandbox.get_sandbox().run_tests(work, env_vars, s.sandbox_timeout_seconds)
        report("Collecting results", 80)
        results_dir = work / "results"
        report_file = results_dir / "report.json"
        rows = parse_report(json.loads(report_file.read_text(encoding="utf-8"))) if report_file.is_file() else []
        cases = (
            {
                tc.key: tc.id
                for tc in db.execute(
                    select(TestCase).where(
                        TestCase.project_id == run.project_id,
                        TestCase.id.in_([uuid.UUID(i) for i in script.test_case_ids]),
                    )
                ).scalars()
            }
            if script.test_case_ids
            else {}
        )
        totals = {"passed": 0, "failed": 0, "skipped": 0, "flaky": 0}
        for position, row in enumerate(rows):
            key = KEY_RE.match(row["title"])
            res = AutomationResult(
                run_id=run.id,
                project_id=run.project_id,
                position=position,
                test_case_id=cases.get(key.group(1)) if key else None,
                title=row["title"][:2000],
                file=row["file"][:300],
                status=row["status"],
                duration_ms=row["duration_ms"],
                error_message=_redact(row["error_message"], secrets) if row["error_message"] else None,
                error_stack=_redact(row["error_stack"], secrets) if row["error_stack"] else None,
            )
            db.add(res)
            db.flush()
            res.artifacts = _store_artifacts(db, run, res.id, row["attachments"], results_dir, run.triggered_by)
            bucket = "failed" if row["status"] in FAILED else row["status"]
            totals[bucket] = totals.get(bucket, 0) + 1
    run.duration_ms = int((time.monotonic() - started) * 1000)
    run.exit_code, run.totals, run.finished_at = result.exit_code, totals, datetime.now(UTC)
    run.log = _redact(result.output, secrets)[-50_000:]
    if result.timed_out:
        run.status, run.error = "error", f"Stopped after {s.sandbox_timeout_seconds} s (sandbox time limit)"
    elif not rows:
        run.status, run.error = "error", "No test results: the suite did not start. See the log."
    else:
        run.status = "failed" if totals["failed"] else "passed"
    activity.record(
        db,
        project_id=run.project_id,
        actor_id=run.triggered_by,
        action=f"automation.run_{run.status}",
        entity_type="automation_run",
        entity_id=run.id,
        summary=f"{run.key} {run.status}: {totals['passed']} passed, {totals['failed']} failed",
    )
    return {"run_id": str(run.id), "status": run.status, **totals}


def mark_failed(db: Session, job: Job) -> None:
    run = db.get(AutomationRun, uuid.UUID(job.input["run_id"])) if job.input.get("run_id") else None
    if run is not None and run.status in ("queued", "running"):
        run.status, run.error, run.finished_at = "error", job.error, datetime.now(UTC)


# ---- reading ------------------------------------------------------------------------------------


def run_out(db: Session, run: AutomationRun, detail: bool = False) -> dict[str, Any]:
    script = db.get(AutomationScript, run.script_id)
    version = db.get(AutomationScriptVersion, run.script_version_id)
    env = db.get(TestEnvironment, run.environment_id) if run.environment_id else None
    out = {
        c: getattr(run, c)
        for c in (
            "id",
            "project_id",
            "key",
            "status",
            "totals",
            "duration_ms",
            "exit_code",
            "error",
            "job_id",
            "started_at",
            "finished_at",
            "created_at",
            "source",
            "ci_url",
            "commit_sha",
        )
    }
    out |= {
        "script": {
            "id": run.script_id,
            "key": script.key if script else "",
            "name": script.name if script else "",
            "version": version.version if version else None,
        },
        "environment": {
            "id": run.environment_id,
            "name": env.name if env else (run.ci_environment or "CI"),
            "base_url": env.base_url if env else "",
        },
    }
    if detail:
        out["log"] = run.log
        keys = dict(db.execute(select(TestCase.id, TestCase.key).where(TestCase.project_id == run.project_id)).all())
        out["results"] = [
            {
                c: getattr(r, c)
                for c in (
                    "id",
                    "title",
                    "file",
                    "status",
                    "duration_ms",
                    "error_message",
                    "error_stack",
                    "artifacts",
                    "analysis",
                    "bug_id",
                    "test_case_id",
                )
            }
            | {"test_case_key": keys.get(r.test_case_id)}
            for r in db.execute(
                select(AutomationResult).where(AutomationResult.run_id == run.id).order_by(AutomationResult.position)
            ).scalars()
        ]
    return out


def get_run(db: Session, project_id: uuid.UUID, run_id: uuid.UUID) -> AutomationRun:
    run = db.get(AutomationRun, run_id)
    if run is None or run.project_id != project_id:
        raise not_found("Run")
    return run


def list_runs(
    db: Session, project_id: uuid.UUID, script_id: uuid.UUID | None, limit: int = 100
) -> list[dict[str, Any]]:
    stmt = select(AutomationRun).where(AutomationRun.project_id == project_id)
    if script_id:
        stmt = stmt.where(AutomationRun.script_id == script_id)
    return [run_out(db, r) for r in db.execute(stmt.order_by(AutomationRun.created_at.desc()).limit(limit)).scalars()]


def cancel(db: Session, access: ProjectAccess, user: User, run_id: uuid.UUID) -> AutomationRun:
    run = get_run(db, access.project_id, run_id)
    if run.status != "queued":
        raise AppError(409, "not_cancellable", "Only queued runs can be cancelled")
    run.status, run.finished_at = "cancelled", datetime.now(UTC)
    if run.job_id:
        job = db.get(Job, run.job_id)
        if job is not None and job.status == "queued":
            job.status = "cancelled"
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="automation.run_cancelled",
        entity_type="automation_run",
        entity_id=run.id,
        summary=f"Cancelled {run.key}",
    )
    return run


def get_result(db: Session, project_id: uuid.UUID, result_id: uuid.UUID) -> AutomationResult:
    r = db.get(AutomationResult, result_id)
    if r is None or r.project_id != project_id:
        raise not_found("Result")
    return r


def get_artifact(db: Session, project_id: uuid.UUID, result_id: uuid.UUID, artifact_id: uuid.UUID) -> Attachment:
    get_result(db, project_id, result_id)
    a = db.get(Attachment, artifact_id)
    if a is None or a.entity_type != "automation_result" or a.entity_id != result_id:
        raise not_found("Artifact")
    return a


# ---- AI: failure analysis -----------------------------------------------------------------------


def start_analysis(db: Session, access: ProjectAccess, user: User, result_id: uuid.UUID) -> Job:
    ensure_active(access)
    if not ai_runtime.llm_configured(user.id):
        raise ai_runtime.not_configured()
    r = get_result(db, access.project_id, result_id)
    if r.status not in FAILED:
        raise AppError(409, "not_failed", "Only failed tests can be analysed")
    return jobs.enqueue(
        db, ANALYSIS_JOB, project_id=access.project_id, created_by=user.id, payload={"result_id": str(r.id)}
    )


def _read(db: Session, artifact_id: str) -> bytes:
    a = db.get(Attachment, uuid.UUID(artifact_id))
    assert a is not None
    with get_storage().open(a.storage_key) as fh:
        return fh.read()


def _case_for(db: Session, r: AutomationResult) -> dict[str, Any] | None:
    if r.test_case_id is None:
        return None
    tc = db.get(TestCase, r.test_case_id)
    v = db.get(TestCaseVersion, tc.approved_version_id or tc.current_version_id) if tc else None
    return (
        {"key": tc.key, "title": v.title, "expected_result": v.expected_result, "steps": v.steps} if tc and v else None
    )


def analyze(db: Session, job: Job, report: Any) -> dict[str, Any]:
    r = db.get(AutomationResult, uuid.UUID(job.input["result_id"]))
    if r is None:
        raise AppError(404, "not_found", "The result no longer exists")
    run = db.get(AutomationRun, r.run_id)
    assert run is not None
    version = db.get(AutomationScriptVersion, run.script_version_id)
    assert version is not None
    snapshot = next(
        (_read(db, a["id"]).decode("utf-8", "replace") for a in r.artifacts if a["kind"] == "error-context"), ""
    )[:20_000]
    images = [model_image(_read(db, a["id"]), a["content_type"]) for a in r.artifacts if a["kind"] == "screenshot"][:1]
    error = "\n\n".join(x for x in (r.error_message, r.error_stack) if x)[:12_000]
    spec = r.file.split("/")[-1]
    files = sorted(version.files, key=lambda f: (not f["path"].endswith(spec), not f["path"].startswith("pages/")))
    pv = ai_runtime.prompt_version_id(db, prompt.FAILURE_TASK, prompt.FAILURE_VERSION, prompt.FAILURE_TEMPLATE_HASH)
    db.commit()
    report("Analysing the failure", 30)
    request = LLMRequest(
        system=prompt.FAILURE_SYSTEM,
        user=prompt.render_failure(
            test_title=r.title, test_case=_case_for(db, r), error=error, snapshot=snapshot, files=files
        ),
        schema=prompt.FAILURE_SCHEMA,
        schema_name="failure_analysis",
        max_output_tokens=get_settings().llm_max_output_tokens,
        images=images,
    )
    out, generation_id = ai_runtime.run_structured(
        db,
        output_model=prompt.FailureAnalysis,
        request=request,
        task=prompt.FAILURE_TASK,
        prompt_version=pv,
        project_id=r.project_id,
        job_id=job.id,
        retrieved_chunk_ids=[],
    )
    texts = {"error": error, "snapshot": snapshot, "code": "\n".join(f["content"] for f in version.files)}
    evidence = [e.model_dump() for e in out.evidence if e.quote.strip() and locate(e.quote, texts[e.source])]
    analysis = out.model_dump() | {"evidence": evidence, "dropped_evidence": len(out.evidence) - len(evidence)}
    if not evidence:  # the diagnosis is not backed by anything we can show
        analysis |= {"category": "unknown", "likely_app_bug": False, "confidence": "low"}
    r.analysis, r.analysis_generation_id = analysis, generation_id
    return {"result_id": str(r.id), "category": analysis["category"]}


# ---- failure → draft bug ------------------------------------------------------------------------


def create_bug(db: Session, access: ProjectAccess, user: User, result_id: uuid.UUID) -> BugReport:
    """A draft bug built only from what the run recorded; nothing is generated, so nothing is invented."""
    ensure_active(access)
    r = get_result(db, access.project_id, result_id)
    if r.status not in FAILED:
        raise AppError(409, "not_failed", "Only failed tests can become bug reports")
    if r.bug_id:
        raise AppError(409, "bug_exists", "A bug report was already created from this failure")
    run = db.get(AutomationRun, r.run_id)
    env = db.get(TestEnvironment, run.environment_id) if run else None
    assert run is not None and env is not None
    tc = db.get(TestCase, r.test_case_id) if r.test_case_id else None
    v = db.get(TestCaseVersion, tc.approved_version_id or tc.current_version_id) if tc else None
    first_line = (r.error_message or "The test failed").strip().splitlines()[0][:240]
    analysis = r.analysis or {}
    title = f"{tc.key if tc else r.title[:60]} fails: " + (analysis.get("summary") or first_line)
    confirm = ["severity", "priority"] + ([] if v and v.steps else ["steps"])
    if not analysis.get("likely_app_bug"):
        confirm.append("actual_result")  # may be a script problem rather than a product defect
    bug = BugReport(
        project_id=access.project_id,
        key=next_key(db, access.project_id, "bug"),
        status="draft",
        title=title[:300],
        module_id=v.module_id if v else None,
        platform="Web",
        device="Chromium (automation sandbox)",
        environment=f"{env.name} ({env.base_url})",
        reported_actual=first_line,
        description=analysis.get("explanation", ""),
        preconditions=[{"text": v.preconditions, "basis": "reported"}] if v and v.preconditions else [],
        steps=[{"text": st, "basis": "reported"} for st in (v.steps if v else [])],
        expected_result=v.expected_result if v else "",
        actual_result=r.error_message or "",
        needs_confirmation=confirm,
        created_by=user.id,
        source_refs=[{"type": "automation_run", "key": run.key, "quote": first_line}]
        + ([{"type": "test_case", "key": tc.key, "quote": v.title}] if tc and v else []),
    )
    db.add(bug)
    db.flush()
    for a in r.artifacts:
        if a["kind"] != "screenshot":
            continue
        key = f"projects/{access.project_id}/bugs/{bug.id}/{uuid7()}.png"
        get_storage().put(key, io.BytesIO(_read(db, a["id"])))
        db.add(
            Attachment(
                project_id=access.project_id,
                entity_type="bug_report",
                entity_id=bug.id,
                filename=a["name"],
                content_type=a["content_type"],
                size_bytes=a["size_bytes"],
                storage_key=key,
                created_by=user.id,
            )
        )
    r.bug_id = bug.id
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="bug.created",
        entity_type="bug_report",
        entity_id=bug.id,
        summary=f"Created {bug.key} from a failed test in {run.key}",
    )
    return bug


# ---- report -------------------------------------------------------------------------------------


def report_markdown(db: Session, run: AutomationRun) -> str:
    d = run_out(db, run, detail=True)
    t = d["totals"]
    lines = [
        f"# Execution report {d['key']}",
        "",
        f"- Script: {d['script']['key']} {d['script']['name']} (v{d['script']['version']})",
        f"- Environment: {d['environment']['name']} ({d['environment']['base_url']})",
        f"- Status: {d['status']}" + (f" — {d['error']}" if d["error"] else ""),
        f"- Started: {d['started_at'] or '-'} · Duration: {(d['duration_ms'] or 0) / 1000:.1f} s",
        f"- Passed {t.get('passed', 0)} · Failed {t.get('failed', 0)} · Skipped {t.get('skipped', 0)}"
        f" · Flaky {t.get('flaky', 0)}",
        "",
        "| Test | Status | Duration |",
        "| --- | --- | --- |",
    ]
    lines += [
        f"| {r['title'].replace('|', '/')} | {r['status']} | {r['duration_ms'] / 1000:.1f} s |" for r in d["results"]
    ]
    failures = [r for r in d["results"] if r["status"] in FAILED]
    if failures:
        lines += ["", "## Failures"]
        for r in failures:
            lines += ["", f"### {r['title']}", "", "```", (r["error_message"] or "")[:3000], "```"]
            if r["analysis"]:
                a = r["analysis"]
                lines += [
                    f"**AI analysis ({a['category']}, {a['confidence']} confidence):** {a['summary']}",
                    "",
                    f"Suggested fix: {a['suggested_fix']}",
                ]
    return "\n".join(lines) + "\n"
