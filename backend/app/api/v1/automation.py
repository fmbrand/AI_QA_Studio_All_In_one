"""Phase 4 routes: test environments, automation scripts, sandbox runs, failure analysis and explore sessions."""

import io
import uuid
import zipfile
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Header, Query, Request, Response, status

from app.api.deps import DB, Admin, CurrentUser, Engineer, Viewer
from app.api.v1.qa import IfMatch, _job, _signed
from app.schemas import automation as s
from app.schemas.common import ok
from app.services import automation, bugs, environments, explore, runs

router = APIRouter(tags=["automation"])
P = "/projects/{project_id}"


# ---- environments -------------------------------------------------------------------------------


@router.get(P + "/environments")
def list_environments(access: Viewer, db: DB) -> dict:
    return ok([environments.env_out(e) for e in environments.list_envs(db, access.project_id)])


@router.post(P + "/environments", status_code=status.HTTP_201_CREATED)
def create_environment(body: s.EnvironmentIn, access: Admin, user: CurrentUser, db: DB) -> dict:
    e = environments.create(db, access, user, body.model_dump())
    db.commit()
    return ok(environments.env_out(e))


@router.patch(P + "/environments/{env_id}")
def update_environment(
    env_id: uuid.UUID, body: s.EnvironmentUpdateIn, access: Admin, user: CurrentUser, db: DB, if_match: IfMatch = None
) -> dict:
    e = environments.update(db, access, user, env_id, body.model_dump(exclude_unset=True), if_match)
    db.commit()
    return ok(environments.env_out(e))


@router.post(P + "/environments/{env_id}/authorize")
def authorize_environment(
    env_id: uuid.UUID, body: s.AuthorizeIn, access: Admin, user: CurrentUser, db: DB, if_match: IfMatch = None
) -> dict:
    e = environments.authorize(db, access, user, env_id, body.authorized, if_match)
    db.commit()
    return ok(environments.env_out(e))


@router.delete(P + "/environments/{env_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_environment(env_id: uuid.UUID, access: Admin, user: CurrentUser, db: DB) -> Response:
    environments.delete(db, access, user, env_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- scripts ------------------------------------------------------------------------------------


@router.get(P + "/automation/scripts")
def list_scripts(access: Viewer, db: DB, status_filter: Annotated[str | None, Query(alias="status")] = None) -> dict:
    return ok(automation.list_scripts(db, access.project_id, status_filter))


@router.post(P + "/automation/scripts", status_code=status.HTTP_201_CREATED)
def create_script(body: s.ScriptIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    sc = automation.create_manual(db, access, user, body.model_dump())
    db.commit()
    return ok(automation.script_out(db, sc, detail=True))


@router.post(P + "/automation/generate", status_code=status.HTTP_202_ACCEPTED)
def generate_scripts(
    body: s.GenerateScriptsIn,
    access: Engineer,
    user: CurrentUser,
    db: DB,
    idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
) -> dict:
    job = automation.start_generation(db, access, user, body.model_dump(), idempotency_key)
    db.commit()
    return ok(_job(job))


@router.get(P + "/automation/scripts/{script_id}")
def get_script(script_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(automation.script_out(db, automation.get_script(db, access.project_id, script_id), detail=True))


@router.patch(P + "/automation/scripts/{script_id}")
def update_script(
    script_id: uuid.UUID, body: s.ScriptUpdateIn, access: Engineer, user: CurrentUser, db: DB, if_match: IfMatch = None
) -> dict:
    sc = automation.update(db, access, user, script_id, body.model_dump(exclude_unset=True), if_match)
    db.commit()
    return ok(automation.script_out(db, sc, detail=True))


@router.post(P + "/automation/scripts/{script_id}/approve")
def approve_script(script_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB, if_match: IfMatch = None) -> dict:
    sc = automation.set_status(db, access, user, script_id, "approved", if_match)
    db.commit()
    return ok(automation.script_out(db, sc, detail=True))


@router.post(P + "/automation/scripts/{script_id}/reject")
def reject_script(
    script_id: uuid.UUID, body: s.RejectIn, access: Engineer, user: CurrentUser, db: DB, if_match: IfMatch = None
) -> dict:
    sc = automation.set_status(db, access, user, script_id, "rejected", if_match, body.reason)
    db.commit()
    return ok(automation.script_out(db, sc, detail=True))


@router.delete(P + "/automation/scripts/{script_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_script(script_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> Response:
    automation.delete(db, access, user, script_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(P + "/automation/scripts/{script_id}/explain", status_code=status.HTTP_202_ACCEPTED)
def explain_script(script_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> dict:
    job = automation.start_explanation(db, access, user, script_id)
    db.commit()
    return ok(_job(job))


@router.get(P + "/automation/scripts/{script_id}/download")
def download_script(script_id: uuid.UUID, access: Viewer, db: DB) -> Response:
    """The current version as a zip, to use in your own repository with the runner's fixtures."""
    sc = automation.get_script(db, access.project_id, script_id)
    detail = automation.script_out(db, sc, detail=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in detail["current"]["files"]:
            z.writestr(f["path"], f["content"])
    name = f"{sc.key}-v{sc.current_version_no}.zip"
    return Response(
        buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


# ---- runs ---------------------------------------------------------------------------------------


@router.post(P + "/automation/execute", status_code=status.HTTP_202_ACCEPTED)
def execute(body: s.ExecuteIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    run = runs.start(db, access, user, body.script_id, body.environment_id)
    db.commit()
    return ok(runs.run_out(db, run))


@router.get(P + "/automation/runs")
def list_runs(access: Viewer, db: DB, script_id: uuid.UUID | None = None) -> dict:
    return ok(runs.list_runs(db, access.project_id, script_id))


@router.get(P + "/automation/runs/{run_id}")
def get_run(run_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(runs.run_out(db, runs.get_run(db, access.project_id, run_id), detail=True))


@router.post(P + "/automation/runs/{run_id}/cancel")
def cancel_run(run_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> dict:
    run = runs.cancel(db, access, user, run_id)
    db.commit()
    return ok(runs.run_out(db, run))


@router.get(P + "/automation/runs/{run_id}/report")
def run_report(run_id: uuid.UUID, access: Viewer, db: DB) -> Response:
    run = runs.get_run(db, access.project_id, run_id)
    return Response(
        runs.report_markdown(db, run),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(run.key)}.md"},
    )


@router.post(P + "/automation/results/{result_id}/analyze", status_code=status.HTTP_202_ACCEPTED)
def analyze_failure(result_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> dict:
    job = runs.start_analysis(db, access, user, result_id)
    db.commit()
    return ok(_job(job))


@router.post(P + "/automation/results/{result_id}/bug", status_code=status.HTTP_201_CREATED)
def bug_from_failure(result_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> dict:
    bug = runs.create_bug(db, access, user, result_id)
    db.commit()
    return ok(bugs.detail(db, access.project_id, bug.id))


@router.get(P + "/automation/results/{result_id}/artifacts/{artifact_id}/url")
def artifact_url(
    result_id: uuid.UUID, artifact_id: uuid.UUID, access: Viewer, user: CurrentUser, db: DB, request: Request
) -> dict:
    a = runs.get_artifact(db, access.project_id, result_id, artifact_id)
    return ok(_signed(request, "attachment_file", a.id, user.id))


# ---- explore ------------------------------------------------------------------------------------


@router.post(P + "/automation/explore", status_code=status.HTTP_202_ACCEPTED)
def start_explore(body: s.ExploreIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    sess = explore.start(db, access, user, body.model_dump())
    db.commit()
    return ok(explore.session_out(db, sess))


@router.get(P + "/automation/explore")
def list_explore(access: Viewer, db: DB) -> dict:
    return ok(explore.list_sessions(db, access.project_id))


@router.get(P + "/automation/explore/{session_id}")
def get_explore(session_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(explore.session_out(db, explore.get_session(db, access.project_id, session_id), detail=True))


def _decide(session_id: uuid.UUID, action_id: uuid.UUID, approve: bool, access: Any, user: Any, db: Any) -> dict:
    explore.decide(db, access, user, session_id, action_id, approve)
    db.commit()
    return ok(explore.session_out(db, explore.get_session(db, access.project_id, session_id), detail=True))


@router.post(P + "/automation/explore/{session_id}/actions/{action_id}/approve")
def approve_action(session_id: uuid.UUID, action_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> dict:
    return _decide(session_id, action_id, True, access, user, db)


@router.post(P + "/automation/explore/{session_id}/actions/{action_id}/reject")
def reject_action(session_id: uuid.UUID, action_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> dict:
    return _decide(session_id, action_id, False, access, user, db)


@router.post(P + "/automation/explore/{session_id}/stop")
def stop_explore(session_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> dict:
    sess = explore.stop(db, access, user, session_id)
    db.commit()
    return ok(explore.session_out(db, sess))
