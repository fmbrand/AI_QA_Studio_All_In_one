"""Team collaboration: comment threads on artifacts, @mentions, one reviewer per artifact, and an inbox."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.models import (
    Assignment,
    AutomationScript,
    BugReport,
    Comment,
    DesignScreen,
    Gap,
    Notification,
    ProjectMember,
    Requirement,
    TestCase,
    User,
)
from app.repositories.access import ProjectAccess
from app.services import activity

MODELS: dict[str, Any] = {
    "requirement": Requirement,
    "gap": Gap,
    "test_case": TestCase,
    "bug_report": BugReport,
    "automation_script": AutomationScript,
    "design_screen": DesignScreen,
}


def entity_label(db: Session, project_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID) -> str:
    """Checks the artifact exists in the project and returns a short name for it (its key or name)."""
    model = MODELS.get(entity_type)
    if model is None:
        raise AppError(422, "invalid_entity", f"Comments are not available on {entity_type}")
    row = db.get(model, entity_id)
    if row is None or row.project_id != project_id or getattr(row, "deleted_at", None) is not None:
        raise not_found(entity_type.replace("_", " ").capitalize())
    return getattr(row, "key", None) or getattr(row, "name", "")


def _members(db: Session, project_id: uuid.UUID, user_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    if not user_ids:
        return set()
    return set(
        db.execute(
            select(ProjectMember.user_id).where(
                ProjectMember.project_id == project_id, ProjectMember.user_id.in_(user_ids)
            )
        ).scalars()
    )


def _notify(
    db: Session,
    project_id: uuid.UUID,
    users: set[uuid.UUID],
    kind: str,
    entity_type: str,
    entity_id: uuid.UUID,
    actor: User,
    summary: str,
) -> None:
    for uid in users - {actor.id}:
        db.add(
            Notification(
                user_id=uid,
                project_id=project_id,
                kind=kind,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_id=actor.id,
                summary=summary[:500],
            )
        )


def _assignee(db: Session, entity_type: str, entity_id: uuid.UUID) -> Assignment | None:
    return db.execute(
        select(Assignment).where(Assignment.entity_type == entity_type, Assignment.entity_id == entity_id)
    ).scalar_one_or_none()


# ---- comments -----------------------------------------------------------------------------------


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    return dict(db.execute(select(User.id, User.name).where(User.id.in_(ids))).all()) if ids else {}


def comment_out(c: Comment, names: dict[uuid.UUID, str]) -> dict[str, Any]:
    return {
        "id": c.id,
        "entity_type": c.entity_type,
        "entity_id": c.entity_id,
        "author_id": c.author_id,
        "author_name": names.get(c.author_id, ""),
        "body": c.body,
        "mentions": c.mentions,
        "created_at": c.created_at,
        "edited_at": c.edited_at,
    }


def thread(db: Session, project_id: uuid.UUID, entity_type: str, entity_id: uuid.UUID) -> dict[str, Any]:
    entity_label(db, project_id, entity_type, entity_id)
    rows = list(
        db.execute(
            select(Comment)
            .where(
                Comment.project_id == project_id,
                Comment.entity_type == entity_type,
                Comment.entity_id == entity_id,
                Comment.deleted_at.is_(None),
            )
            .order_by(Comment.created_at)
        ).scalars()
    )
    a = _assignee(db, entity_type, entity_id)
    names = _names(db, {c.author_id for c in rows} | ({a.assignee_id} if a else set()))
    return {
        "comments": [comment_out(c, names) for c in rows],
        "assignee": {"id": a.assignee_id, "name": names.get(a.assignee_id, "")} if a else None,
    }


def add_comment(
    db: Session,
    access: ProjectAccess,
    user: User,
    entity_type: str,
    entity_id: uuid.UUID,
    body: str,
    mentions: list[uuid.UUID],
) -> Comment:
    label = entity_label(db, access.project_id, entity_type, entity_id)
    wanted = set(mentions)
    valid = _members(db, access.project_id, wanted)
    if wanted - valid:
        raise AppError(422, "invalid_mention", "You can only mention members of this project")
    c = Comment(
        project_id=access.project_id,
        entity_type=entity_type,
        entity_id=entity_id,
        author_id=user.id,
        body=body.strip(),
        mentions=sorted(valid),
    )
    db.add(c)
    db.flush()
    snippet = c.body if len(c.body) <= 140 else c.body[:139] + "…"
    _notify(
        db,
        access.project_id,
        valid,
        "mention",
        entity_type,
        entity_id,
        user,
        f"{user.name} mentioned you on {label}: {snippet}",
    )
    a = _assignee(db, entity_type, entity_id)
    if a and a.assignee_id not in valid:
        _notify(
            db,
            access.project_id,
            {a.assignee_id},
            "comment",
            entity_type,
            entity_id,
            user,
            f"{user.name} commented on {label}, which you review: {snippet}",
        )
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="comment.added",
        entity_type=entity_type,
        entity_id=entity_id,
        summary=f"Commented on {label}",
    )
    return c


def _own(db: Session, project_id: uuid.UUID, comment_id: uuid.UUID, user: User) -> Comment:
    c = db.get(Comment, comment_id)
    if c is None or c.project_id != project_id or c.deleted_at is not None:
        raise not_found("Comment")
    if c.author_id != user.id:
        raise AppError(403, "forbidden", "You can only change your own comments")
    return c


def edit_comment(db: Session, access: ProjectAccess, user: User, comment_id: uuid.UUID, body: str) -> Comment:
    c = _own(db, access.project_id, comment_id, user)
    c.body, c.edited_at = body.strip(), datetime.now(UTC)
    return c


def delete_comment(db: Session, access: ProjectAccess, user: User, comment_id: uuid.UUID) -> None:
    c = _own(db, access.project_id, comment_id, user)
    c.deleted_at = datetime.now(UTC)


# ---- assignments --------------------------------------------------------------------------------


def assign(
    db: Session,
    access: ProjectAccess,
    user: User,
    entity_type: str,
    entity_id: uuid.UUID,
    assignee_id: uuid.UUID | None,
) -> dict[str, Any] | None:
    label = entity_label(db, access.project_id, entity_type, entity_id)
    current = _assignee(db, entity_type, entity_id)
    if assignee_id is None:
        if current:
            db.delete(current)
            activity.record(
                db,
                project_id=access.project_id,
                actor_id=user.id,
                action="assignment.cleared",
                entity_type=entity_type,
                entity_id=entity_id,
                summary=f"Cleared the reviewer of {label}",
            )
        return None
    if not _members(db, access.project_id, {assignee_id}):
        raise AppError(422, "invalid_assignee", "The reviewer must be a member of this project")
    if current and current.assignee_id == assignee_id:
        return {"id": assignee_id}
    if current:
        current.assignee_id, current.assigned_by, current.created_at = assignee_id, user.id, datetime.now(UTC)
    else:
        db.add(
            Assignment(
                project_id=access.project_id,
                entity_type=entity_type,
                entity_id=entity_id,
                assignee_id=assignee_id,
                assigned_by=user.id,
            )
        )
    name = _names(db, {assignee_id}).get(assignee_id, "")
    _notify(
        db,
        access.project_id,
        {assignee_id},
        "assignment",
        entity_type,
        entity_id,
        user,
        f"{user.name} asked you to review {label}",
    )
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="assignment.set",
        entity_type=entity_type,
        entity_id=entity_id,
        summary=f"Asked {name} to review {label}",
    )
    return {"id": assignee_id, "name": name}


def my_assignments(db: Session, user: User, project_ids: Any) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Assignment)
        .where(Assignment.assignee_id == user.id, Assignment.project_id.in_(project_ids))
        .order_by(Assignment.created_at.desc())
        .limit(100)
    ).scalars()
    out = []
    for a in rows:
        try:
            label = entity_label(db, a.project_id, a.entity_type, a.entity_id)
        except AppError:
            continue  # the artifact was deleted
        out.append(
            {
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "project_id": a.project_id,
                "label": label,
                "assigned_at": a.created_at,
            }
        )
    return out


# ---- notifications ------------------------------------------------------------------------------


def notifications(db: Session, user: User, unread_only: bool) -> dict[str, Any]:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = db.execute(stmt.order_by(Notification.created_at.desc()).limit(50)).scalars()
    unread = db.execute(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
    ).scalar_one()
    return {
        "unread": unread,
        "items": [
            {
                c: getattr(n, c)
                for c in ("id", "project_id", "kind", "entity_type", "entity_id", "summary", "read_at", "created_at")
            }
            for n in rows
        ],
    }


def mark_read(db: Session, user: User, notification_id: uuid.UUID | None) -> None:
    stmt = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if notification_id:
        stmt = stmt.where(Notification.id == notification_id)
    db.execute(stmt.values(read_at=datetime.now(UTC)))
