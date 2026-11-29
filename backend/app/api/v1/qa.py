"""Phase 3 routes: Figma Analyzer, Gap Analysis, Test Case Generator, Bug Report Generator."""

import uuid
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Header, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import DB, Admin, CurrentUser, Engineer, Viewer
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.pagination import clamp_limit
from app.core.security import sign_file_token, verify_file_token
from app.integrations.storage import get_storage, iter_file
from app.models import Attachment, DesignScreen, Module
from app.repositories.access import get_project_access
from app.schemas import qa as s
from app.schemas.common import ok
from app.schemas.documents import JobOut
from app.services import bugs, designs, exports, gaps, test_cases
from app.services.documents import stage_upload
from app.services.filetypes import EVIDENCE_FAMILIES, IMAGE_FAMILIES

router = APIRouter(tags=["qa"])
IfMatch = Annotated[str | None, Header()]


def _changes(body: BaseModel, nullable: set[str]) -> dict[str, Any]:
    """Fields the client sent; null clears a field only where clearing is allowed."""
    full = body.model_dump()  # nested items keep their defaults; only top-level fields are "unset"
    return {k: full[k] for k in body.model_fields_set if full[k] is not None or k in nullable}


def _job(job: Any) -> dict[str, Any]:
    return JobOut.model_validate(job).model_dump()


async def _stage_all(files: list[UploadFile], families: frozenset[str]) -> list[Any]:
    staged = []
    try:
        for f in files:
            staged.append(await stage_upload(f, families))
    except BaseException:
        for st in staged:
            st.cleanup()
        raise
    return staged


def _signed(request: Request, route: str, object_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, Any]:
    url = str(request.url_for(route, token=sign_file_token(object_id, user_id)))
    return {"url": url, "expires_in": get_settings().signed_url_seconds}


def _stream(db: DB, token: str, model: Any) -> StreamingResponse:
    parsed = verify_file_token(token)
    row = db.get(model, parsed[0]) if parsed else None
    if row is None or getattr(row, "deleted_at", None) or get_project_access(db, row.project_id, parsed[1]) is None:
        raise AppError(404, "not_found", "This link is invalid or has expired")
    name = getattr(row, "filename", "file")
    return StreamingResponse(iter_file(get_storage().open(row.storage_key)), media_type=row.content_type,
                             headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}",
                                      "X-Content-Type-Options": "nosniff",
                                      "Cache-Control": "private, no-store"})  # fmt: skip


# ---- Figma Analyzer -----------------------------------------------------------------------------


@router.get("/projects/{project_id}/figma")
def figma_status(access: Viewer, db: DB) -> dict:
    return ok(designs.figma_status(db, access.project_id) | {"files": [
        {"id": f.id, "file_key": f.file_key, "name": f.name, "last_modified": f.last_modified, "frames": f.frames,
         "updated_at": f.updated_at} for f in designs.list_files(db, access.project_id)]})  # fmt: skip


@router.post("/projects/{project_id}/figma/connect")
def figma_connect(body: s.FigmaConnectIn, access: Admin, user: CurrentUser, db: DB) -> dict:
    out = designs.connect(db, access, user, body.token)
    db.commit()
    return ok(out)


@router.delete("/projects/{project_id}/figma/connect", status_code=status.HTTP_204_NO_CONTENT)
def figma_disconnect(access: Admin, user: CurrentUser, db: DB) -> Response:
    designs.disconnect(db, access, user)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/figma/files", status_code=status.HTTP_201_CREATED)
def figma_add_file(body: s.FigmaFileIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    f = designs.add_file(db, access, user, body.url)
    db.commit()
    return ok(
        {"id": f.id, "file_key": f.file_key, "name": f.name, "last_modified": f.last_modified, "frames": f.frames}
    )


@router.post("/projects/{project_id}/figma/files/{file_id}/import", status_code=status.HTTP_202_ACCEPTED)
def figma_import(file_id: uuid.UUID, body: s.FigmaImportIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    job = designs.import_frames(db, access, user, file_id, body.node_ids, body.module_id)
    db.commit()
    return ok(_job(job))


@router.get("/projects/{project_id}/design-screens")
def list_screens(access: Viewer, db: DB, module_id: uuid.UUID | None = None, status_filter: Annotated[
        str | None, Query(alias="status")] = None) -> dict:  # fmt: skip
    return ok(designs.list_screens(db, access.project_id, module_id, status_filter))


@router.post("/projects/{project_id}/design-screens", status_code=status.HTTP_201_CREATED)
async def upload_screens(access: Engineer, user: CurrentUser, db: DB, files: Annotated[list[UploadFile], File()],
                         module_id: Annotated[uuid.UUID | None, Form()] = None) -> dict:  # fmt: skip
    """Upload screenshots; their order is kept. Analysis starts automatically when a model is configured."""
    if len(files) > 30:
        raise AppError(422, "too_many_files", "Upload at most 30 screenshots at a time")
    staged = await _stage_all(files, IMAGE_FAMILIES)
    try:
        screens, job = designs.upload_screens(db, access, user, staged, module_id)
        db.commit()
    finally:
        for st in staged:
            st.cleanup()
    return ok({"screens": [designs.screen_out(sc, []) for sc in screens], "job": _job(job) if job else None})


@router.post("/projects/{project_id}/design-screens/analyze", status_code=status.HTTP_202_ACCEPTED)
def analyze_screens(body: s.AnalyzeScreensIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    job = designs.analyze(db, access, user, body.screen_ids)
    db.commit()
    return ok(_job(job))


@router.get("/projects/{project_id}/design-screens/{screen_id}")
def get_screen(screen_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(designs.screen_detail(db, access.project_id, screen_id))


@router.patch("/projects/{project_id}/design-screens/{screen_id}")
def update_screen(screen_id: uuid.UUID, body: s.ScreenUpdateIn, access: Engineer, user: CurrentUser, db: DB,
                  if_match: IfMatch = None) -> dict:  # fmt: skip
    designs.update_screen(db, access, user, screen_id, _changes(body, {"module_id"}), if_match)
    db.commit()
    return ok(designs.screen_detail(db, access.project_id, screen_id))


@router.post("/projects/{project_id}/design-screens/{screen_id}/approve")
def approve_screen(screen_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB, if_match: IfMatch = None) -> dict:
    designs.approve(db, access, user, screen_id, if_match)
    db.commit()
    return ok(designs.screen_detail(db, access.project_id, screen_id))


@router.delete("/projects/{project_id}/design-screens/{screen_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_screen(screen_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> Response:
    designs.delete_screen(db, access, user, screen_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/design-screens/{screen_id}/image-url")
def screen_image_url(screen_id: uuid.UUID, access: Viewer, user: CurrentUser, db: DB, request: Request) -> dict:
    designs.get_screen(db, access.project_id, screen_id)
    return ok(_signed(request, "screen_image", screen_id, user.id))


@router.get("/files/screens/{token}", name="screen_image")
def screen_image(token: str, db: DB) -> StreamingResponse:
    return _stream(db, token, DesignScreen)


# ---- Gap Analysis -------------------------------------------------------------------------------


@router.post("/projects/{project_id}/gap-analysis", status_code=status.HTTP_202_ACCEPTED)
def start_gap_analysis(body: s.GapAnalysisIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    run, job = gaps.start(db, access, user, body.module_ids, body.include_designs, body.instructions)
    db.commit()
    return ok({"analysis_id": run.id, "job": _job(job)})


@router.get("/projects/{project_id}/gap-analyses")
def list_gap_analyses(access: Viewer, db: DB) -> dict:
    return ok([{"id": r.id, "job_id": r.job_id, "scope": r.scope, "summary": r.summary, "created_at": r.created_at}
               for r in gaps.list_runs(db, access.project_id)])  # fmt: skip


@router.get("/projects/{project_id}/gaps")
def list_gaps(access: Viewer, db: DB, status_filter: Annotated[str | None, Query(alias="status")] = None,
              priority: str | None = None, basis: str | None = None, category: str | None = None,
              module_id: uuid.UUID | None = None, analysis_id: uuid.UUID | None = None,
              q: Annotated[str | None, Query(max_length=200)] = None, cursor: str | None = None,
              limit: Annotated[int | None, Query(ge=1, le=200)] = None) -> dict:  # fmt: skip
    filters = {"status": status_filter, "priority": priority, "basis": basis, "category": category,
               "module_id": module_id, "analysis_id": analysis_id, "q": q}  # fmt: skip
    items, page = gaps.list_gaps(db, access.project_id, filters=filters, cursor=cursor, limit=clamp_limit(limit))
    return ok(items, page)


@router.post("/projects/{project_id}/gaps/bulk-status")
def bulk_gaps(body: s.GapBulkIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    result = gaps.bulk_status(db, access, user, [(i.id, i.version) for i in body.items], body.status)
    db.commit()
    return ok(result)


@router.get("/projects/{project_id}/gaps/{gap_id}")
def get_gap(gap_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(gaps.detail(db, access.project_id, gap_id))


@router.patch("/projects/{project_id}/gaps/{gap_id}")
def update_gap(gap_id: uuid.UUID, body: s.GapUpdateIn, access: Engineer, user: CurrentUser, db: DB,
               if_match: IfMatch = None) -> dict:  # fmt: skip
    gaps.update(db, access, user, gap_id, _changes(body, {"feature", "module_id", "resolution_note"}), if_match)
    db.commit()
    return ok(gaps.detail(db, access.project_id, gap_id))


@router.delete("/projects/{project_id}/gaps/{gap_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_gap(gap_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> Response:
    gaps.delete(db, access, user, gap_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- Test Case Generator ------------------------------------------------------------------------


@router.get("/projects/{project_id}/test-suites")
def list_suites(access: Viewer, db: DB) -> dict:
    return ok(
        [
            {"id": x.id, "name": x.name, "description": x.description}
            for x in test_cases.list_suites(db, access.project_id)
        ]
    )


@router.post("/projects/{project_id}/test-suites", status_code=status.HTTP_201_CREATED)
def create_suite(body: s.SuiteIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    suite = test_cases.create_suite(db, access, user, body.name, body.description)
    db.commit()
    return ok({"id": suite.id, "name": suite.name, "description": suite.description})


def _case_filters(**kw: Any) -> dict[str, Any]:
    return {k: v for k, v in kw.items() if v}


@router.get("/projects/{project_id}/test-cases")
def list_test_cases(access: Viewer, db: DB, status_filter: Annotated[str | None, Query(alias="status")] = None,
                    module_id: uuid.UUID | None = None, suite_id: uuid.UUID | None = None,
                    test_type: str | None = None, priority: str | None = None, requirement_id: uuid.UUID | None = None,
                    q: Annotated[str | None, Query(max_length=200)] = None, cursor: str | None = None,
                    limit: Annotated[int | None, Query(ge=1, le=200)] = None) -> dict:  # fmt: skip
    filters = _case_filters(status=status_filter, module_id=module_id, suite_id=suite_id, test_type=test_type,
                            priority=priority, requirement_id=requirement_id, q=q)  # fmt: skip
    items, page = test_cases.list_cases(db, access.project_id, filters, cursor, clamp_limit(limit))
    return ok(items, page)


@router.post("/projects/{project_id}/test-cases", status_code=status.HTTP_201_CREATED)
def create_test_case(body: s.TestCaseIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    tc = test_cases.create_manual(db, access, user, body.model_dump())
    db.commit()
    return ok(test_cases.detail(db, access.project_id, tc.id))


@router.post("/projects/{project_id}/test-cases/generate", status_code=status.HTTP_202_ACCEPTED)
def generate_test_cases(body: s.GenerateIn, access: Engineer, user: CurrentUser, db: DB,
                        idempotency_key: Annotated[str | None, Header(max_length=100)] = None) -> dict:  # fmt: skip
    job = test_cases.start_generation(db, access, user, body.model_dump(), idempotency_key)
    db.commit()
    return ok(_job(job))


@router.post("/projects/{project_id}/test-cases/bulk-status")
def bulk_test_cases(body: s.TestCaseBulkIn, access: Engineer, user: CurrentUser, db: DB) -> dict:
    result = test_cases.bulk_status(db, access, user, [(i.id, i.version) for i in body.items], body.status)
    db.commit()
    return ok(result)


@router.post("/projects/{project_id}/test-cases/export")
def export_test_cases(body: s.ExportIn, access: Viewer, db: DB) -> Response:
    # shortcut: built in the request; fine for a few thousand cases, move to a job for larger projects.
    cases = test_cases.all_for_export(
        db,
        access.project_id,
        _case_filters(
            status=body.status, module_id=body.module_id, suite_id=body.suite_id, test_type=body.test_type, q=body.q
        ),
    )
    modules = dict(db.execute(select(Module.id, Module.name).where(Module.project_id == access.project_id)).all())
    extended = body.columns == "extended"
    header = [*exports.DEFAULT_COLUMNS, *(exports.EXTRA_COLUMNS if extended else ())]
    rows = exports.test_case_rows(cases, modules, extended)
    title = f"{access.project.name} — test cases"
    content, media = {
        "xlsx": (lambda: exports.to_xlsx(header, rows, title),
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        "csv": (lambda: exports.to_csv(header, rows), "text/csv; charset=utf-8"),
        "pdf": (lambda: exports.to_pdf(header, rows, title), "application/pdf"),
    }[body.format]  # fmt: skip
    filename = f"{access.project.name}-test-cases.{body.format}"
    return Response(
        content(),
        media_type=media,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
            "X-Row-Count": str(len(rows)),
        },
    )


@router.get("/projects/{project_id}/test-cases/{case_id}")
def get_test_case(case_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(test_cases.detail(db, access.project_id, case_id))


@router.patch("/projects/{project_id}/test-cases/{case_id}")
def update_test_case(case_id: uuid.UUID, body: s.TestCaseUpdateIn, access: Engineer, user: CurrentUser, db: DB,
                     if_match: IfMatch = None) -> dict:  # fmt: skip
    changes = _changes(body, {"module_id", "suite_id", "user_role"})
    reason = changes.pop("change_reason", None)
    test_cases.update(db, access, user, case_id, changes, reason, if_match)
    db.commit()
    return ok(test_cases.detail(db, access.project_id, case_id))


@router.post("/projects/{project_id}/test-cases/{case_id}/approve")
def approve_test_case(
    case_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB, if_match: IfMatch = None
) -> dict:
    test_cases.set_status(db, access, user, case_id, "approved", if_match)
    db.commit()
    return ok(test_cases.detail(db, access.project_id, case_id))


@router.post("/projects/{project_id}/test-cases/{case_id}/reject")
def reject_test_case(case_id: uuid.UUID, body: s.RejectIn, access: Engineer, user: CurrentUser, db: DB,
                     if_match: IfMatch = None) -> dict:  # fmt: skip
    test_cases.set_status(db, access, user, case_id, "rejected", if_match, body.reason)
    db.commit()
    return ok(test_cases.detail(db, access.project_id, case_id))


@router.delete("/projects/{project_id}/test-cases/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_test_case(case_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> Response:
    test_cases.delete(db, access, user, case_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- Bug Report Generator -----------------------------------------------------------------------


@router.post("/projects/{project_id}/bugs/generate", status_code=status.HTTP_202_ACCEPTED)
async def generate_bug(access: Engineer, user: CurrentUser, db: DB,
                       title: Annotated[str, Form(min_length=3, max_length=300)],
                       module_id: Annotated[uuid.UUID | None, Form()] = None,
                       platform: Annotated[str | None, Form(max_length=80)] = None,
                       device: Annotated[str | None, Form(max_length=200)] = None,
                       actual: Annotated[str, Form(max_length=5000)] = "",
                       notes: Annotated[str, Form(max_length=5000)] = "",
                       style: Annotated[str, Form(pattern="^(professional|bug_report)$")] = "professional",
                       files: Annotated[list[UploadFile] | None, File()] = None) -> dict:  # fmt: skip
    """Only the title is required. Screenshots are read by the model; recordings are kept as evidence."""
    if files and len(files) > 10:
        raise AppError(422, "too_many_files", "Attach at most 10 files")
    staged = await _stage_all(files or [], EVIDENCE_FAMILIES)
    try:
        fields = {"title": title.strip(), "module_id": module_id, "platform": platform, "device": device,
                  "reported_actual": actual, "reported_notes": notes, "style": style}  # fmt: skip
        bug, job = bugs.create(db, access, user, fields, staged)
        db.commit()
    finally:
        for st in staged:
            st.cleanup()
    return ok({"bug": bugs.detail(db, access.project_id, bug.id), "job": _job(job)})


@router.get("/projects/{project_id}/bugs")
def list_bugs(access: Viewer, db: DB, status_filter: Annotated[str | None, Query(alias="status")] = None,
              severity: str | None = None, priority: str | None = None, module_id: uuid.UUID | None = None,
              q: Annotated[str | None, Query(max_length=200)] = None, cursor: str | None = None,
              limit: Annotated[int | None, Query(ge=1, le=200)] = None) -> dict:  # fmt: skip
    filters = {"status": status_filter, "severity": severity, "priority": priority, "module_id": module_id, "q": q}
    items, page = bugs.list_bugs(db, access.project_id, filters, cursor, clamp_limit(limit))
    return ok(items, page)


@router.get("/projects/{project_id}/bugs/{bug_id}")
def get_bug(bug_id: uuid.UUID, access: Viewer, db: DB) -> dict:
    return ok(bugs.detail(db, access.project_id, bug_id))


@router.patch("/projects/{project_id}/bugs/{bug_id}")
def update_bug(bug_id: uuid.UUID, body: s.BugUpdateIn, access: Engineer, user: CurrentUser, db: DB,
               if_match: IfMatch = None) -> dict:  # fmt: skip
    changes = _changes(body, {"severity", "priority", "suggested_root_cause", "module_id"})
    for field in ("steps", "preconditions"):
        if field in changes:
            changes[field] = [dict(x) for x in changes[field]]
    bugs.update(db, access, user, bug_id, changes, if_match)
    db.commit()
    return ok(bugs.detail(db, access.project_id, bug_id))


@router.delete("/projects/{project_id}/bugs/{bug_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_bug(bug_id: uuid.UUID, access: Engineer, user: CurrentUser, db: DB) -> Response:
    bugs.delete(db, access, user, bug_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/bugs/{bug_id}/export")
def export_bug(bug_id: uuid.UUID, access: Viewer, db: DB,
               style: Annotated[str | None, Query(pattern="^(professional|bug_report)$")] = None,
               ) -> Response:  # fmt: skip
    bug = bugs.detail(db, access.project_id, bug_id)
    module = db.get(Module, bug["module_id"]).name if bug["module_id"] else ""
    text = exports.bug_markdown(bug, module, style or bug["style"])
    return Response(
        text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(bug['key'])}.md"},
    )


@router.get("/projects/{project_id}/bugs/{bug_id}/attachments/{attachment_id}/url")
def attachment_url(bug_id: uuid.UUID, attachment_id: uuid.UUID, access: Viewer, user: CurrentUser, db: DB,
                   request: Request) -> dict:  # fmt: skip
    a = bugs.get_attachment(db, access.project_id, bug_id, attachment_id)
    return ok(_signed(request, "attachment_file", a.id, user.id))


@router.get("/files/attachments/{token}", name="attachment_file")
def attachment_file(token: str, db: DB) -> StreamingResponse:
    return _stream(db, token, Attachment)
