"""Build the citable `<source>` blocks Phase 3 prompts send: requirements, design components, gaps, passages.

Each builder returns (blocks for the prompt, Source map for grounding). Ids are short and typed
(R1, D1, G1, S1) so the model can cite them and grounding can check every quote."""

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.grounding import Source
from ai_engine.prompts.common import Block
from app.models import DesignComponent, DesignScreen, Gap, Requirement, RequirementVersion
from app.services import context

Built = tuple[list[Block], dict[str, Source]]


def _add(built: Built, prefix: str, kind: str, label: str, text: str, ref: dict, char_start: int | None = None) -> None:  # type: ignore[type-arg]
    sid = f"{prefix}{sum(1 for b in built[0] if b.source_id.startswith(prefix)) + 1}"
    built[0].append(Block(sid, kind, label, text))
    built[1][sid] = Source(sid, text, ref, char_start)


def _in_modules(column, module_ids: list[uuid.UUID] | None):  # type: ignore[no-untyped-def]
    return True if not module_ids else column.in_(module_ids)


def requirements(db: Session, built: Built, project_id: uuid.UUID, *, module_ids: list[uuid.UUID] | None,
                 statuses: Iterable[str], requirement_ids: list[uuid.UUID] | None = None,
                 limit: int = 150) -> None:  # fmt: skip
    stmt = (
        select(Requirement, RequirementVersion)
        .join(RequirementVersion, RequirementVersion.id == Requirement.current_version_id)
        .where(Requirement.project_id == project_id, Requirement.deleted_at.is_(None),
               Requirement.status.in_(list(statuses)), _in_modules(RequirementVersion.module_id, module_ids))
        .order_by(Requirement.key)
        .limit(limit)
    )  # fmt: skip
    if requirement_ids:
        stmt = stmt.where(Requirement.id.in_(requirement_ids))
    for req, v in db.execute(stmt).all():
        criteria = "".join(f"\n- {c}" for c in v.acceptance_criteria)
        text = f"{req.key}: {v.title}\n{v.description}" + (f"\nAcceptance criteria:{criteria}" if criteria else "")
        ref = {"type": "requirement", "requirement_id": str(req.id), "key": req.key, "version": v.version}
        _add(built, "R", "requirement", f"{req.key} ({req.status})", text, ref)


def designs(db: Session, built: Built, project_id: uuid.UUID, *, module_ids: list[uuid.UUID] | None,
            approved_only: bool, limit: int = 200) -> None:  # fmt: skip
    statuses = ["approved"] if approved_only else ["approved", "draft"]
    rows = db.execute(
        select(DesignScreen, DesignComponent)
        .join(DesignComponent, DesignComponent.screen_id == DesignScreen.id)
        .where(DesignScreen.project_id == project_id, DesignScreen.deleted_at.is_(None),
               DesignScreen.status.in_(statuses), _in_modules(DesignScreen.module_id, module_ids))
        .order_by(DesignScreen.position, DesignComponent.position)
        .limit(limit)
    ).all()  # fmt: skip
    for screen, c in rows:
        parts = [f"Screen: {screen.name}", f"{c.name} ({c.type}, {c.basis})"]
        if c.expected_behavior:
            parts.append(f"Expected behaviour: {c.expected_behavior}")
        for label, values in (("Validations", c.validations), ("Edge cases", c.edge_cases),
                              ("Not defined by the design", c.missing_information)):  # fmt: skip
            if values:
                parts.append(f"{label}: " + "; ".join(values))
        ref = {"type": "design", "screen_id": str(screen.id), "component_id": str(c.id), "screen": screen.name,
               "component": c.name}  # fmt: skip
        _add(built, "D", "design", f"{screen.name} › {c.name}", "\n".join(parts), ref)


def gaps(db: Session, built: Built, project_id: uuid.UUID, *, module_ids: list[uuid.UUID] | None,
         statuses: Iterable[str], limit: int = 100) -> None:  # fmt: skip
    rows = db.execute(
        select(Gap).where(Gap.project_id == project_id, Gap.deleted_at.is_(None), Gap.status.in_(list(statuses)),
                          _in_modules(Gap.module_id, module_ids)).order_by(Gap.key).limit(limit)
    ).scalars()  # fmt: skip
    for g in rows:
        text = f"{g.key}: {g.title}\n{g.description}\nSuggested: {g.suggestion}"
        _add(built, "G", "gap", g.key, text, {"type": "gap", "gap_id": str(g.id), "key": g.key})


def passages(db: Session, built: Built, project_id: uuid.UUID, *, query: str, module_ids: list[uuid.UUID] | None,
             k: int = 8) -> None:  # fmt: skip
    seen = {s.ref.get("chunk_id") for s in built[1].values()}
    for hit in context.search(db, project_id, query, module_ids=module_ids or None, k=k):
        if str(hit["chunk_id"]) in seen:
            continue
        ref = {"type": "document", "document_id": str(hit["document_id"]),
               "document_version_id": str(hit["document_version_id"]), "document_title": hit["document_title"],
               "chunk_id": str(hit["chunk_id"]), "page": hit["page"], "sheet": hit["sheet"]}  # fmt: skip
        _add(built, "S", "document", hit["document_title"], hit["content"], ref, char_start=hit["char_start"])


def empty() -> Built:
    return [], {}
