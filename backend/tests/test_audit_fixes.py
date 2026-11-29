"""Regression tests for the audit findings fixed before Phase 3. Each one fails on the old code."""

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update

from ai_engine.documents.chunking import chunk_document
from ai_engine.documents.parsers import ParsedDocument, Segment
from app.core.config import Settings
from app.models import ContextChunk, Job
from app.services import ai_runtime, context
from app.worker import runner
from app.worker.runner import claim, recover_stale, run_job, run_pending
from tests.conftest import Api, create_project
from tests.files import make_docx


def upload(api: Api, pid: str, name: str, content: bytes):  # type: ignore[no-untyped-def]
    return api.post(f"/api/v1/projects/{pid}/documents", files={"file": (name, content)})


def test_semantic_search_survives_other_projects_crowding_the_index(owner: Api, outsider: Api,
                                                                     session_factory: Any) -> None:  # fmt: skip
    mine = create_project(owner, "Mine")["id"]
    theirs = create_project(outsider, "Theirs")["id"]
    upload(owner, mine, "mine.md", b"Refund requests are reviewed by the support lead.")
    upload(outsider, theirs, "theirs.md", b"refund requests reviewed")
    run_pending(session_factory)
    with session_factory() as db:
        # 60 distinct chunks in the other project that sit closer to the query than ours: more than the
        # HNSW candidate list (ef_search = 40). Distinct vectors matter: pgvector merges identical ones.
        template = db.execute(select(ContextChunk).where(ContextChunk.project_id == uuid.UUID(theirs))).scalar_one()
        texts = [f"refund requests reviewed case{i}" for i in range(60)]
        for i, (content, vector) in enumerate(zip(texts, ai_runtime.get_embedder().embed(texts), strict=True)):
            db.add(
                ContextChunk(
                    project_id=template.project_id,
                    document_id=template.document_id,
                    document_version_id=template.document_version_id,
                    chunk_index=i + 1,
                    content=content,
                    char_start=0,
                    char_end=len(content),
                    embedding=vector,
                    embedding_model="hash-v1",
                )
            )
        db.commit()
    with session_factory() as db:
        # Push the planner hard toward any index-ordered plan, as on a large table.
        db.execute(text("SET LOCAL enable_seqscan = off; SET LOCAL enable_sort = off"))
        hits = context.search(db, uuid.UUID(mine), "refund requests reviewed")
    assert hits and hits[0]["document_title"] == "mine"
    assert hits[0]["similarity"] is not None, "the semantic half found the project's chunk"


def test_chunking_large_text_is_linear() -> None:
    text_ = ("The customer books a slot and pays. " * 40 + "\n\n") * 1100  # ~1.6M characters
    doc = ParsedDocument(text=text_, segments=[Segment(0, len(text_))])
    started = time.monotonic()
    chunks = chunk_document(doc, 1200, 200)
    assert len(chunks) > 1000
    assert time.monotonic() - started < 5, "chunking copied the text prefix for every chunk"


def test_stale_jobs_are_requeued_and_the_old_worker_cannot_save(session_factory: Any) -> None:
    calls: list[str] = []

    @runner.handler("test_takeover")
    def slow(db, job, report):  # type: ignore[no-untyped-def]
        calls.append("ran")
        with session_factory() as other:  # meanwhile, recovery hands the job to another worker
            other.execute(update(Job).where(Job.id == job.id).values(attempts=Job.attempts + 1))
            other.commit()
        return {"saved": True}

    with session_factory() as db:
        job = Job(kind="test_takeover", input={}, status="queued")
        db.add(job)
        db.commit()
        job_id = job.id
    with session_factory() as db:
        assert claim(db) == job_id
        assert claim(db) is None, "a running job is never claimed twice"
    run_job(session_factory, job_id)
    with session_factory() as db:
        done = db.get(Job, job_id)
        assert calls == ["ran"] and done.status == "running" and done.result is None, "the stale run saved nothing"
        db.execute(update(Job).where(Job.id == job_id).values(locked_at=datetime.now(UTC) - timedelta(hours=1)))
        db.commit()
        assert recover_stale(db) == 1
        assert db.execute(select(Job.status).where(Job.id == job_id)).scalar_one() == "queued"
    runner.HANDLERS.pop("test_takeover")


def test_approving_requires_the_version_the_reviewer_saw(owner: Api, project: dict[str, Any]) -> None:
    base = f"/api/v1/projects/{project['id']}/requirements"
    req = owner.post(base, json={"type": "functional", "title": "Customer can cancel"}).json()["data"]
    owner.patch(f"{base}/{req['id']}", json={"title": "Customer can cancel up to 2 h before"},
                headers={"If-Match": '"1"'})  # fmt: skip
    stale = owner.post(f"{base}/{req['id']}/approve", headers={"If-Match": '"1"'})
    assert stale.status_code == 412, "someone edited it to v2; approving v1 must not approve v2"
    bulk = owner.post(f"{base}/bulk-status", json={"items": [{"id": req["id"], "version": 1}], "status": "approved"})
    assert bulk.json()["data"]["stale"] == [req["id"]] and bulk.json()["data"]["changed"] == []
    assert owner.post(f"{base}/{req['id']}/approve", headers={"If-Match": '"2"'}).json()["data"]["status"] == "approved"


def test_zip_bombs_are_refused(owner: Api, project: dict[str, Any], monkeypatch: Any) -> None:
    from app.services import filetypes

    monkeypatch.setattr(filetypes, "MAX_UNPACKED_BYTES", 1000)
    res = upload(owner, project["id"], "spec.docx", make_docx(["Title", "x" * 5000]))
    assert res.status_code == 413 and "expands" in res.json()["detail"]


def test_dev_signing_key_is_not_the_published_constant() -> None:
    secret = Settings(environment="development", jwt_secret="").effective_jwt_secret
    assert "dev-only" not in secret and len(secret) >= 48
    assert Settings(environment="development", jwt_secret="").effective_jwt_secret == secret, "stable per process"
