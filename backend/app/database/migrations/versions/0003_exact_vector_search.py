"""Drop the global HNSW index: semantic search is exact within a project.

An approximate index over all projects returned the nearest chunks of every project and then filtered,
so a project's own chunks could be missed entirely (see tests/test_audit_fixes.py).

Revision ID: 0003_exact_vector_search
Revises: 0002_context_engine
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_exact_vector_search"
down_revision: str | None = "0002_context_engine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index("ix_context_chunks_embedding", table_name="context_chunks")


def downgrade() -> None:
    op.create_index(
        "ix_context_chunks_embedding", "context_chunks", ["embedding"], unique=False, postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64}, postgresql_ops={"embedding": "vector_cosine_ops"},
    )  # fmt: skip
