"""Figma Analyzer: Figma connection and import, screenshot upload, AI screen analysis, review."""

import io
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ai_engine.llm.base import LLMError, LLMRequest
from ai_engine.prompts import design_analysis as prompt
from app.core import crypto
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.core.ids import uuid7
from app.integrations import figma
from app.integrations.storage import get_storage
from app.models import (
    DesignComponent,
    DesignScreen,
    FigmaConnection,
    FigmaFile,
    Job,
    Module,
    Project,
    Requirement,
    RequirementVersion,
    User,
)
from app.repositories.access import ProjectAccess
from app.services import activity, ai_runtime, jobs
from app.services.documents import StagedFile
from app.services.modules import get_module
from app.services.projects import ensure_active, require_version

IMPORT_JOB = "design_import"
ANALYSIS_JOB = "design_analysis"
MAX_IMAGE_SIDE = 2000  # larger screenshots are downscaled before they are sent to the model
_COMPONENT_FIELDS = ("name", "type", "basis", "expected_behavior", "user_actions", "validations", "edge_cases",
                     "missing_information")  # fmt: skip


# ---- Figma connection ----------------------------------------------------------------------------


def _connection(db: Session, project_id: uuid.UUID) -> FigmaConnection | None:
    return db.execute(select(FigmaConnection).where(FigmaConnection.project_id == project_id)).scalar_one_or_none()


def _token(db: Session, project_id: uuid.UUID) -> str:
    conn = _connection(db, project_id)
    if conn is None:
        raise AppError(409, "figma_not_connected", "Connect Figma for this project first.")
    return crypto.decrypt(conn.token_encrypted)


def figma_status(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
    conn = _connection(db, project_id)
    return {"connected": conn is not None, "handle": conn.figma_handle if conn else None,
            "connected_at": conn.updated_at if conn else None}  # fmt: skip


def connect(db: Session, access: ProjectAccess, user: User, token: str) -> dict[str, Any]:
    ensure_active(access)
    handle = figma.me(token.strip())  # validates the token before anything is stored
    encrypted = crypto.encrypt(token.strip())
    conn = _connection(db, access.project_id)
    if conn is None:
        db.add(FigmaConnection(project_id=access.project_id, token_encrypted=encrypted, figma_handle=handle,
                               created_by=user.id))  # fmt: skip
    else:
        conn.token_encrypted, conn.figma_handle = encrypted, handle
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="figma.connected",
        entity_type="project",
        entity_id=access.project_id,
        summary=f"Connected Figma as {handle}",
    )
    db.flush()
    return figma_status(db, access.project_id)


def disconnect(db: Session, access: ProjectAccess, user: User) -> None:
    db.execute(delete(FigmaConnection).where(FigmaConnection.project_id == access.project_id))
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="figma.disconnected",
        entity_type="project",
        entity_id=access.project_id,
        summary="Disconnected Figma",
    )


def add_file(db: Session, access: ProjectAccess, user: User, url: str) -> FigmaFile:
    """Add (or refresh) a Figma file: its name and top-level frames."""
    ensure_active(access)
    key = figma.parse_file_key(url)
    name, last_modified, frames = figma.file_frames(_token(db, access.project_id), key)
    row = db.execute(select(FigmaFile).where(FigmaFile.project_id == access.project_id, FigmaFile.file_key == key)
                     ).scalar_one_or_none()  # fmt: skip
    if row is None:
        row = FigmaFile(project_id=access.project_id, file_key=key, name=name, created_by=user.id)
        db.add(row)
    row.name, row.last_modified, row.frames = name[:300], last_modified, frames
    db.flush()
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="figma.file_added",
        entity_type="figma_file",
        entity_id=row.id,
        summary=f"Added Figma file {name} ({len(frames)} frames)",
    )
    return row


def list_files(db: Session, project_id: uuid.UUID) -> list[FigmaFile]:
    return list(db.execute(select(FigmaFile).where(FigmaFile.project_id == project_id)
                           .order_by(FigmaFile.created_at.desc())).scalars())  # fmt: skip


def import_frames(db: Session, access: ProjectAccess, user: User, file_id: uuid.UUID, node_ids: list[str],
                  module_id: uuid.UUID | None) -> Job:  # fmt: skip
    ensure_active(access)
    file = db.get(FigmaFile, file_id)
    if file is None or file.project_id != access.project_id:
        raise not_found("Figma file")
    known = {f["node_id"] for f in file.frames}
    unknown = [n for n in node_ids if n not in known]
    if unknown:
        raise AppError(422, "unknown_frames", "Some frames are not in this file; refresh the file and try again.",
                       extra={"node_ids": unknown})  # fmt: skip
    if module_id:
        get_module(db, access.project_id, module_id)
    _token(db, access.project_id)  # fail now, not in the worker, if Figma is not connected
    return jobs.enqueue(db, IMPORT_JOB, project_id=access.project_id, created_by=user.id,
                        payload={"figma_file_id": str(file_id), "node_ids": node_ids,
                                 "module_id": str(module_id) if module_id else None})  # fmt: skip


# ---- screens ------------------------------------------------------------------------------------


def _next_position(db: Session, project_id: uuid.UUID) -> int:
    return (db.execute(select(func.max(DesignScreen.position)).where(DesignScreen.project_id == project_id))
            .scalar_one() or 0) + 1  # fmt: skip


def _store_image(project_id: uuid.UUID, screen_id: uuid.UUID, data: bytes, extension: str) -> str:
    key = f"projects/{project_id}/designs/{screen_id}{extension}"
    get_storage().put(key, io.BytesIO(data))
    return key


def upload_screens(db: Session, access: ProjectAccess, user: User, staged: list[StagedFile],
                   module_id: uuid.UUID | None) -> tuple[list[DesignScreen], Job | None]:  # fmt: skip
    """Store screenshots in upload order. Analysis is queued when a model is configured."""
    ensure_active(access)
    if module_id:
        get_module(db, access.project_id, module_id)
    position = _next_position(db, access.project_id)
    screens = []
    for offset, file in enumerate(staged):
        screen_id = uuid7()
        key = _store_image(access.project_id, screen_id, file.path.read_bytes(), file.ftype.extension)
        screen = DesignScreen(id=screen_id, project_id=access.project_id, module_id=module_id, source="upload",
                              name=Path(file.filename).stem[:300], position=position + offset, filename=file.filename,
                              content_type=file.ftype.content_type, storage_key=key, created_by=user.id)  # fmt: skip
        db.add(screen)
        screens.append(screen)
    db.flush()
    activity.record(db, project_id=access.project_id, actor_id=user.id, action="design.uploaded",
                    entity_type="design_screen", entity_id=screens[0].id,
                    summary=f"Uploaded {len(screens)} screen(s)")  # fmt: skip
    job = _queue_analysis(db, access.project_id, user.id, screens) if ai_runtime.llm_configured(user.id) else None
    return screens, job


def _queue_analysis(db: Session, project_id: uuid.UUID, user_id: uuid.UUID, screens: list[DesignScreen]) -> Job:
    for s in screens:
        s.status, s.error = "analyzing", None
    return jobs.enqueue(db, ANALYSIS_JOB, project_id=project_id, created_by=user_id,
                        payload={"screen_ids": [str(s.id) for s in screens]})  # fmt: skip


def analyze(db: Session, access: ProjectAccess, user: User, screen_ids: list[uuid.UUID]) -> Job:
    ensure_active(access)
    if not ai_runtime.llm_configured(user.id):
        raise ai_runtime.not_configured()
    screens = [get_screen(db, access.project_id, sid) for sid in dict.fromkeys(screen_ids)]
    busy = [s.name for s in screens if s.status == "analyzing"]
    if busy:
        raise AppError(409, "already_analyzing", "Already being analysed: " + ", ".join(busy[:5]))
    return _queue_analysis(db, access.project_id, user.id, screens)


def get_screen(db: Session, project_id: uuid.UUID, screen_id: uuid.UUID) -> DesignScreen:
    screen = db.execute(select(DesignScreen).where(DesignScreen.id == screen_id, DesignScreen.project_id == project_id,
                                                   DesignScreen.deleted_at.is_(None))).scalar_one_or_none()  # fmt: skip
    if screen is None:
        raise not_found("Screen")
    return screen


def _components(db: Session, screen_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[DesignComponent]]:
    out: dict[uuid.UUID, list[DesignComponent]] = {s: [] for s in screen_ids}
    if screen_ids:
        for c in db.execute(select(DesignComponent).where(DesignComponent.screen_id.in_(screen_ids))
                            .order_by(DesignComponent.position)).scalars():  # fmt: skip
            out[c.screen_id].append(c)
    return out


def screen_out(screen: DesignScreen, components: list[DesignComponent], detail: bool = False) -> dict[str, Any]:
    out = {c: getattr(screen, c) for c in (
        "id", "project_id", "module_id", "source", "figma_node_id", "name", "position", "filename", "status",
        "summary", "states", "flows", "open_questions", "error", "version", "approved_at", "created_at", "updated_at",
    )}  # fmt: skip
    out["component_count"] = len(components)
    out["unknown_count"] = sum(1 for c in components if c.basis == "unknown" or c.missing_information)
    if detail:
        out["components"] = [{f: getattr(c, f) for f in ("id", *_COMPONENT_FIELDS)} for c in components]
    return out


def list_screens(
    db: Session, project_id: uuid.UUID, module_id: uuid.UUID | None, status: str | None
) -> list[dict[str, Any]]:  # noqa: E501
    stmt = select(DesignScreen).where(DesignScreen.project_id == project_id, DesignScreen.deleted_at.is_(None))
    if module_id:
        stmt = stmt.where(DesignScreen.module_id == module_id)
    if status:
        stmt = stmt.where(DesignScreen.status == status)
    screens = list(db.execute(stmt.order_by(DesignScreen.position)).scalars())
    comps = _components(db, [s.id for s in screens])
    return [screen_out(s, comps[s.id]) for s in screens]


def screen_detail(db: Session, project_id: uuid.UUID, screen_id: uuid.UUID) -> dict[str, Any]:
    screen = get_screen(db, project_id, screen_id)
    return screen_out(screen, _components(db, [screen.id])[screen.id], detail=True)


def update_screen(db: Session, access: ProjectAccess, user: User, screen_id: uuid.UUID, data: dict[str, Any],
                  if_match: str | None) -> DesignScreen:  # fmt: skip
    """Edit the analysis. Components are matched by id (kept), created (no id) or removed (left out).
    An approved screen returns to draft so the edit is reviewed."""
    ensure_active(access)
    screen = get_screen(db, access.project_id, screen_id)
    require_version(screen.version, if_match)
    if screen.status == "analyzing":
        raise AppError(409, "already_analyzing", "Wait for the analysis to finish before editing")
    if "module_id" in data:
        if data["module_id"]:
            get_module(db, access.project_id, data["module_id"])
        screen.module_id = data["module_id"]
    for field in ("name", "summary", "states", "flows", "open_questions"):
        if data.get(field) is not None:
            setattr(screen, field, data[field])
    if data.get("components") is not None:
        existing = {c.id: c for c in _components(db, [screen.id])[screen.id]}
        keep: set[uuid.UUID] = set()
        for position, item in enumerate(data["components"]):
            comp = existing.get(item.get("id")) if item.get("id") else None
            if comp is None:
                comp = DesignComponent(project_id=screen.project_id, screen_id=screen.id)
                db.add(comp)
            for f in _COMPONENT_FIELDS:
                setattr(comp, f, item[f])
            comp.position = position
            if comp.id:
                keep.add(comp.id)
        for cid, comp in existing.items():
            if cid not in keep:
                db.delete(comp)
    screen.version += 1
    if screen.status == "approved":
        screen.status, screen.approved_at, screen.approved_by = "draft", None, None
    elif screen.status in ("pending", "failed"):  # an analysis written by hand is reviewable like the AI's
        screen.status, screen.error = "draft", None
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="design.updated",
        entity_type="design_screen",
        entity_id=screen.id,
        summary=f"Edited screen {screen.name}",
    )
    return screen


def approve(db: Session, access: ProjectAccess, user: User, screen_id: uuid.UUID, if_match: str | None) -> DesignScreen:
    ensure_active(access)
    screen = get_screen(db, access.project_id, screen_id)
    require_version(screen.version, if_match)
    if screen.status != "draft":
        raise AppError(409, "not_reviewable", f"Only analysed drafts can be approved (this one is {screen.status})")
    screen.status, screen.approved_by, screen.approved_at = "approved", user.id, datetime.now(UTC)
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="design.approved",
        entity_type="design_screen",
        entity_id=screen.id,
        summary=f"Approved screen {screen.name}",
    )
    return screen


def delete_screen(db: Session, access: ProjectAccess, user: User, screen_id: uuid.UUID) -> None:
    ensure_active(access)
    screen = get_screen(db, access.project_id, screen_id)
    screen.deleted_at = datetime.now(UTC)
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="design.deleted",
        entity_type="design_screen",
        entity_id=screen.id,
        summary=f"Deleted screen {screen.name}",
    )


# ---- worker side --------------------------------------------------------------------------------


def model_image(data: bytes, content_type: str) -> tuple[str, bytes]:
    """Downscale big screenshots so they stay within model image limits; small ones pass through."""
    with Image.open(io.BytesIO(data)) as img:
        if max(img.size) <= MAX_IMAGE_SIDE and len(data) <= 3_500_000:
            return content_type, data
        img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
        out = io.BytesIO()
        img.convert("RGB").save(out, format="JPEG", quality=85)
        return "image/jpeg", out.getvalue()


def _analyze_screen(db: Session, screen: DesignScreen, project: Project, modules: list[Module], job: Job,
                    prompt_version: uuid.UUID, layers: list[str]) -> None:  # fmt: skip
    with get_storage().open(screen.storage_key) as fh:
        image = model_image(fh.read(), screen.content_type)
    module = next((m for m in modules if m.id == screen.module_id), None)
    related = db.execute(
        select(Requirement.key, RequirementVersion.title)
        .join(RequirementVersion, RequirementVersion.id == Requirement.current_version_id)
        .where(Requirement.project_id == project.id, Requirement.deleted_at.is_(None), Requirement.status != "rejected",
               RequirementVersion.module_id == screen.module_id if screen.module_id else True)
        .limit(60)
    ).all()  # fmt: skip
    request = LLMRequest(
        system=prompt.SYSTEM,
        user=prompt.render_user(project={"name": project.name, "platform": project.platform,
                                         "domain": project.business_domain},
                                modules=[m.name for m in modules], screen_name=screen.name,
                                module=module.name if module else None, figma_layers=layers,
                                related_requirements=[f"{k}: {t}" for k, t in related]),
        schema=prompt.SCHEMA, schema_name="design_analysis",
        max_output_tokens=get_settings().llm_max_output_tokens, images=[image],
    )  # fmt: skip
    output, generation_id = ai_runtime.run_structured(
        db, output_model=prompt.ScreenAnalysis, request=request, task=prompt.TASK, prompt_version=prompt_version,
        project_id=project.id, job_id=job.id, retrieved_chunk_ids=[],
    )  # fmt: skip
    db.execute(delete(DesignComponent).where(DesignComponent.screen_id == screen.id))
    for position, c in enumerate(output.components):
        db.add(DesignComponent(project_id=project.id, screen_id=screen.id, position=position, name=c.name[:200],
                               type=c.type, basis=c.basis, expected_behavior=c.expected_behavior,
                               user_actions=c.user_actions, validations=c.validations, edge_cases=c.edge_cases,
                               missing_information=c.missing_information))  # fmt: skip
    if screen.source == "upload" and screen.name == Path(screen.filename).stem:
        screen.name = output.screen_name[:300] or screen.name  # a file name like IMG_2041 is not a screen name
    screen.summary, screen.states = output.summary, output.states.model_dump()
    screen.flows, screen.open_questions = output.flows, output.open_questions
    screen.status, screen.error, screen.ai_generation_id = "draft", None, generation_id
    screen.version += 1


def run_analysis(db: Session, job: Job, report: Any, screen_ids: list[uuid.UUID] | None = None,
                 layers: dict[uuid.UUID, list[str]] | None = None) -> dict[str, Any]:  # fmt: skip
    """Analyse each screen still marked 'analyzing'. Screens are independent: one failure does not undo others."""
    ids = screen_ids or [uuid.UUID(s) for s in job.input["screen_ids"]]
    project = db.get(Project, job.project_id)
    assert project is not None
    modules = list(db.execute(select(Module).where(Module.project_id == project.id)).scalars())
    pv = ai_runtime.prompt_version_id(db, prompt.TASK, prompt.VERSION, prompt.TEMPLATE_HASH)
    db.commit()
    done = failed = 0
    for number, sid in enumerate(ids, start=1):
        screen = db.get(DesignScreen, sid)
        if screen is None or screen.deleted_at is not None or screen.status != "analyzing":
            continue  # already finished in an earlier attempt, or removed
        report(f"Analysing {screen.name} ({number} of {len(ids)})", 5 + int(90 * (number - 1) / len(ids)))
        try:
            _analyze_screen(db, screen, project, modules, job, pv, (layers or {}).get(sid, []))
            done += 1
        except LLMError as exc:
            if exc.retryable:
                raise
            db.rollback()
            screen = db.get(DesignScreen, sid)
            assert screen is not None
            screen.status, screen.error = "failed", str(exc)
            failed += 1
        db.commit()
    return {"analyzed": done, "failed": failed}


def run_import(db: Session, job: Job, report: Any) -> dict[str, Any]:
    """Render the chosen Figma frames, store them as screens, then analyse them if a model is configured."""
    file = db.get(FigmaFile, uuid.UUID(job.input["figma_file_id"]))
    if file is None:
        raise AppError(404, "not_found", "The Figma file was removed")
    token = _token(db, file.project_id)
    node_ids: list[str] = job.input["node_ids"]
    names = {f["node_id"]: f["name"] for f in file.frames}
    # A retried job keeps the screens its earlier attempt already imported instead of importing them twice.
    screens = list(db.execute(select(DesignScreen).where(
        DesignScreen.figma_file_id == file.id, DesignScreen.figma_node_id.in_(node_ids),
        DesignScreen.created_at >= job.created_at, DesignScreen.deleted_at.is_(None))).scalars())  # fmt: skip
    todo = [n for n in node_ids if n not in {s.figma_node_id for s in screens}]
    report("Rendering frames in Figma", 5)
    images = figma.render_png(token, file.file_key, todo) if todo else {}
    texts = figma.text_layers(token, file.file_key, node_ids)
    module_id = uuid.UUID(job.input["module_id"]) if job.input.get("module_id") else None
    position = _next_position(db, file.project_id)
    layers = {s.id: texts.get(s.figma_node_id or "", []) for s in screens}
    ai_on = ai_runtime.llm_configured(job.created_by)
    for offset, node_id in enumerate(n for n in todo if n in images):
        screen_id = uuid7()
        key = _store_image(file.project_id, screen_id, images[node_id], ".png")
        screen = DesignScreen(id=screen_id, project_id=file.project_id, module_id=module_id, source="figma",
                              figma_file_id=file.id, figma_node_id=node_id, name=(names.get(node_id) or node_id)[:300],
                              position=position + offset, filename=f"{node_id}.png", content_type="image/png",
                              storage_key=key, created_by=job.created_by,
                              status="analyzing" if ai_on else "pending")  # fmt: skip
        db.add(screen)
        screens.append(screen)
        layers[screen_id] = texts.get(node_id, [])
    activity.record(db, project_id=file.project_id, actor_id=job.created_by, action="figma.imported",
                    entity_type="figma_file", entity_id=file.id,
                    summary=f"Imported {len(screens)} frame(s) from {file.name}")  # fmt: skip
    db.commit()
    result: dict[str, Any] = {"imported": len(screens), "skipped": len(node_ids) - len(screens), "analyzed": 0}
    if screens and ai_on:
        result.update(run_analysis(db, job, report, [s.id for s in screens], layers))
    return result
