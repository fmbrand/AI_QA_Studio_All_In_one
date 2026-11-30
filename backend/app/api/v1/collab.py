"""Phase 5 routes: traceability, change impact, analytics, comments, assignments, notifications, GitHub, CI."""

import json
import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import DB, Admin, CurrentUser, Engineer, Viewer
from app.api.v1.qa import _job
from app.core.errors import AppError
from app.repositories.access import member_project_ids
from app.schemas import collab as s
from app.schemas.common import ok
from app.services import analytics, collab, github, impact, traceability

router = APIRouter(tags=["traceability & collaboration"])
P = "/projects/{project_id}"
MAX_REPORT_BYTES = 20 * 1024 * 1024
_bearer = HTTPBearer(auto_error=False)


# ---- traceability and impact --------------------------------------------------------------------


@router.get(P + "/traceability")
def trace_matrix(
    access: Viewer,
    db: DB,
    module_id: uuid.UUID | None = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    uncovered: bool = False,
) -> dict:
    return ok(traceability.matrix(db, access.project_id, module_id, status_filter, uncovered))


@router.get(P + "/traceability/requirements/{requirement_id}")
def trace_requirement(requirement_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(traceability.requirement_trace(db, access.project_id, requirement_id))


@router.post(P + "/requirements/{requirement_id}/impact", status_code=status.HTTP_201_CREATED)
def analyze_impact(requirement_id: uuid.UUID, body: s.ImpactIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    a = impact.analyze(db, access, user, requirement_id, body.from_version)
    db.commit()
    return ok(impact.out(db, a))


@router.get(P + "/impact-analyses")
def list_impact(access: Viewer, db: DB, requirement_id: uuid.UUID | None = None) -> dict:
    return ok(impact.list_for(db, access.project_id, requirement_id))


@router.get(P + "/impact-analyses/{analysis_id}")
def get_impact(analysis_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(impact.out(db, impact.get(db, access.project_id, analysis_id)))


@router.post(P + "/impact-analyses/{analysis_id}/suggest", status_code=status.HTTP_202_ACCEPTED)
def suggest_impact(analysis_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> dict:
    job = impact.start_suggestions(db, access, user, analysis_id)
    db.commit()
    return ok(_job(job))


@router.post(P + "/impact-analyses/{analysis_id}/suggestions/{suggestion_id}")
def decide_impact(
    analysis_id: uuid.UUID, suggestion_id: str, body: s.DecisionIn, access: Engineer, user: CurrentUser, db: DB
) -> dict:
    a = impact.decide(db, access, user, analysis_id, suggestion_id, body.action)
    db.commit()
    return ok(impact.out(db, a))


@router.get(P + "/analytics")
def project_analytics(
    access: Viewer,
    db: DB,
    module_id: uuid.UUID | None = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> dict:
    return ok(
        analytics.project(
            db, access.project_id, module_id=module_id, start=date_from, end=date_to, status=status_filter
        )
    )


# ---- comments and assignments -------------------------------------------------------------------


@router.get(P + "/comments")
def list_comments(access: Viewer, db: DB, entity_type: s.EntityType, entity_id: uuid.UUID) -> dict:
    return ok(collab.thread(db, access.project_id, entity_type, entity_id))


@router.post(P + "/comments", status_code=status.HTTP_201_CREATED)
def add_comment(body: s.CommentIn, access: Viewer, user: CurrentUser, db: DB) -> dict:
    """Every member, viewers included, can discuss an artifact."""
    collab.add_comment(db, access, user, body.entity_type, body.entity_id, body.body, body.mentions)
    db.commit()
    return ok(collab.thread(db, access.project_id, body.entity_type, body.entity_id))


@router.patch(P + "/comments/{comment_id}")
def edit_comment(comment_id: uuid.UUID, body: s.CommentEditIn, access: Viewer, user: CurrentUser, db: DB) -> dict:
    c = collab.edit_comment(db, access, user, comment_id, body.body)
    db.commit()
    return ok(collab.thread(db, access.project_id, c.entity_type, c.entity_id))


@router.delete(P + "/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comment(comment_id: uuid.UUID, access: Viewer, user: CurrentUser, db: DB) -> Response:
    collab.delete_comment(db, access, user, comment_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(P + "/assignments")
def set_assignment(body: s.AssignIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    result = collab.assign(db, access, user, body.entity_type, body.entity_id, body.assignee_id)
    db.commit()
    return ok({"assignee": result})


@router.get("/me/assignments")
def my_assignments(user: CurrentUser, db: DB) -> dict:
    return ok(collab.my_assignments(db, user, member_project_ids(user.id)))


@router.get("/notifications")
def list_notifications(user: CurrentUser, db: DB, unread: bool = False) -> dict:
    return ok(collab.notifications(db, user, unread))


@router.post("/notifications/read")
def read_notifications(user: CurrentUser, db: DB, notification_id: uuid.UUID | None = None) -> dict:
    collab.mark_read(db, user, notification_id)
    db.commit()
    return ok(collab.notifications(db, user, False))


# ---- GitHub and CI ------------------------------------------------------------------------------


@router.get(P + "/github")
def github_status(access: Viewer, db: DB) -> dict:
    return ok(github.status(db, access.project_id))


@router.put(P + "/github")
def github_connect(body: s.GitHubConnectIn, access: Admin, user: CurrentUser, db: DB) -> dict:
    out = github.connect(db, access, user, body.model_dump())
    db.commit()
    return ok(out)


@router.delete(P + "/github", status_code=status.HTTP_204_NO_CONTENT)
def github_disconnect(access: Admin, user: CurrentUser, db: DB) -> Response:
    github.disconnect(db, access, user)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(P + "/automation/scripts/{script_id}/github", status_code=status.HTTP_201_CREATED)
def github_push(script_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> dict:
    record = github.push(db, access, user, script_id)
    db.commit()
    return ok(
        {
            "pr_url": record.pr_url,
            "pr_number": record.pr_number,
            "branch": record.branch,
            "script_version": record.script_version,
        }
    )


@router.get(P + "/automation/scripts/{script_id}/github")
def github_pushes(script_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(github.pushes(db, access.project_id, script_id))


@router.get(P + "/ci-tokens")
def list_ci_tokens(access: Admin, db: DB) -> dict:
    return ok([github.token_out(t) for t in github.list_tokens(db, access.project_id)])


@router.post(P + "/ci-tokens", status_code=status.HTTP_201_CREATED)
def create_ci_token(body: s.CITokenIn, access: Admin, user: CurrentUser, db: DB) -> dict:
    t, raw = github.create_token(db, access, user, body.name)
    db.commit()
    return ok(github.token_out(t) | {"token": raw})  # shown once


@router.delete(P + "/ci-tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_ci_token(token_id: uuid.UUID, access: Admin, user: CurrentUser, db: DB) -> Response:
    github.revoke_token(db, access, user, token_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/ci/runs", status_code=status.HTTP_201_CREATED, tags=["ci"])
async def ci_report(
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    script_key: Annotated[str, Form(max_length=20)],
    script_version: Annotated[int, Form(ge=1)],
    report: Annotated[UploadFile, File()],
    commit_sha: Annotated[str | None, Form(max_length=64)] = None,
    run_url: Annotated[str | None, Form(max_length=500)] = None,
    environment: Annotated[str | None, Form(max_length=200)] = None,
) -> dict:
    """CI pipelines report Playwright JSON results here with a project CI token (never a user session)."""
    raw = credentials.credentials if credentials else ""
    if not raw.startswith(github.TOKEN_PREFIX):
        raise AppError(401, "unauthorized", "Send a project CI token as the bearer token")
    project_id = github.token_project(db, raw)
    data = await report.read(MAX_REPORT_BYTES + 1)
    if len(data) > MAX_REPORT_BYTES:
        raise AppError(413, "too_large", "The report is larger than 20 MB")
    try:
        parsed = json.loads(data)
    except (ValueError, UnicodeDecodeError) as exc:
        raise AppError(422, "invalid_report", "The report is not Playwright JSON") from exc
    if not isinstance(parsed, dict):
        raise AppError(422, "invalid_report", "The report is not Playwright JSON")
    run = github.record_ci_run(
        db,
        project_id,
        script_key=script_key.upper(),
        script_version=script_version,
        report=parsed,
        commit_sha=commit_sha,
        run_url=run_url,
        environment=environment,
    )
    db.commit()
    return ok({"run": run.key, "status": run.status, "totals": run.totals})
