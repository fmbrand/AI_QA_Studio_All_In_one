"""Phase 3: Figma connections and files, design screens and components, gap analyses and gaps,
test suites, test cases with versions, bug reports and attachments.

Revision ID: 0004_qa_modules
Revises: 0003_exact_vector_search
Create Date: 2026-11-29 13:27:34.910695
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_qa_modules"
down_revision: str | None = "0003_exact_vector_search"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "attachments",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.UUID(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_attachments_created_by_users")),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_attachments_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attachments")),
    )
    op.create_index("ix_attachments_entity", "attachments", ["entity_type", "entity_id"], unique=False)
    op.create_table(
        "figma_connections",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("token_encrypted", sa.Text(), nullable=False),
        sa.Column("figma_handle", sa.String(length=200), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_figma_connections_created_by_users")),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_figma_connections_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_figma_connections")),
        sa.UniqueConstraint("project_id", name=op.f("uq_figma_connections_project_id")),
    )
    op.create_table(
        "figma_files",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("file_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("last_modified", sa.String(length=40), nullable=True),
        sa.Column("frames", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_figma_files_created_by_users")),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_figma_files_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_figma_files")),
        sa.UniqueConstraint("project_id", "file_key", name="uq_figma_files_project_key"),
    )
    op.create_table(
        "test_suites",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_test_suites_created_by_users")),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_test_suites_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_suites")),
    )
    op.create_index(
        "uq_test_suites_project_name", "test_suites", ["project_id", sa.literal_column("lower(name)")], unique=True
    )
    op.create_table(
        "gap_analyses",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("scope", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_gap_analyses_created_by_users")),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], name=op.f("fk_gap_analyses_job_id_jobs"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_gap_analyses_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gap_analyses")),
    )
    op.create_table(
        "test_cases",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.String(length=20), nullable=False),
        sa.Column("suite_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="draft", nullable=False),
        sa.Column("current_version_id", sa.UUID(), nullable=True),
        sa.Column("current_version_no", sa.Integer(), server_default="1", nullable=False),
        sa.Column("approved_version_id", sa.UUID(), nullable=True),
        sa.Column("possible_duplicate_of", sa.UUID(), nullable=True),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'approved', 'rejected')", name=op.f("ck_test_cases_status_valid")),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_test_cases_created_by_users")),
        sa.ForeignKeyConstraint(
            ["possible_duplicate_of"],
            ["test_cases.id"],
            name=op.f("fk_test_cases_possible_duplicate_of_test_cases"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_test_cases_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name=op.f("fk_test_cases_reviewed_by_users")),
        sa.ForeignKeyConstraint(
            ["suite_id"], ["test_suites.id"], name=op.f("fk_test_cases_suite_id_test_suites"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_cases")),
    )
    op.create_index("ix_test_cases_project_status", "test_cases", ["project_id", "status"], unique=False)
    op.create_index("uq_test_cases_project_key", "test_cases", ["project_id", "key"], unique=True)
    op.create_table(
        "bug_reports",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="generating", nullable=False),
        sa.Column("style", sa.String(length=16), server_default="professional", nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("module_id", sa.UUID(), nullable=True),
        sa.Column("platform", sa.String(length=80), nullable=True),
        sa.Column("device", sa.String(length=200), nullable=True),
        sa.Column("reported_actual", sa.Text(), server_default="", nullable=False),
        sa.Column("reported_notes", sa.Text(), server_default="", nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("environment", sa.Text(), server_default="", nullable=False),
        sa.Column("preconditions", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("steps", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("expected_result", sa.Text(), server_default="", nullable=False),
        sa.Column("actual_result", sa.Text(), server_default="", nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=True),
        sa.Column("priority", sa.String(length=4), nullable=True),
        sa.Column("suggested_root_cause", sa.Text(), nullable=True),
        sa.Column("needs_confirmation", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("source_refs", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("ai_generation_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "priority IS NULL OR priority IN ('P0', 'P1', 'P2', 'P3')", name=op.f("ck_bug_reports_priority_valid")
        ),
        sa.CheckConstraint(
            "severity IS NULL OR severity IN ('blocker', 'critical', 'major', 'minor', 'trivial')",
            name=op.f("ck_bug_reports_severity_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('generating', 'draft', 'final', 'failed')", name=op.f("ck_bug_reports_status_valid")
        ),
        sa.CheckConstraint("style IN ('professional', 'bug_report')", name=op.f("ck_bug_reports_style_valid")),
        sa.ForeignKeyConstraint(
            ["ai_generation_id"],
            ["ai_generations.id"],
            name=op.f("fk_bug_reports_ai_generation_id_ai_generations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_bug_reports_created_by_users")),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], name=op.f("fk_bug_reports_job_id_jobs"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["module_id"], ["modules.id"], name=op.f("fk_bug_reports_module_id_modules"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_bug_reports_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bug_reports")),
    )
    op.create_index("ix_bug_reports_project_created", "bug_reports", ["project_id", "created_at"], unique=False)
    op.create_index("uq_bug_reports_project_key", "bug_reports", ["project_id", "key"], unique=True)
    op.create_table(
        "design_screens",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("module_id", sa.UUID(), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("figma_file_id", sa.UUID(), nullable=True),
        sa.Column("figma_node_id", sa.String(length=64), nullable=True),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("summary", sa.Text(), server_default="", nullable=False),
        sa.Column("states", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("flows", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("open_questions", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("ai_generation_id", sa.UUID(), nullable=True),
        sa.Column("approved_by", sa.UUID(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("source IN ('upload', 'figma')", name=op.f("ck_design_screens_source_valid")),
        sa.CheckConstraint(
            "status IN ('pending', 'analyzing', 'draft', 'approved', 'failed')",
            name=op.f("ck_design_screens_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["ai_generation_id"],
            ["ai_generations.id"],
            name=op.f("fk_design_screens_ai_generation_id_ai_generations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], name=op.f("fk_design_screens_approved_by_users")),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_design_screens_created_by_users")),
        sa.ForeignKeyConstraint(
            ["figma_file_id"],
            ["figma_files.id"],
            name=op.f("fk_design_screens_figma_file_id_figma_files"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["module_id"], ["modules.id"], name=op.f("fk_design_screens_module_id_modules"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_design_screens_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_design_screens")),
    )
    op.create_index("ix_design_screens_project_position", "design_screens", ["project_id", "position"], unique=False)
    op.create_table(
        "gaps",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.String(length=20), nullable=False),
        sa.Column("analysis_id", sa.UUID(), nullable=True),
        sa.Column("module_id", sa.UUID(), nullable=True),
        sa.Column("feature", sa.String(length=200), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("impact", sa.Text(), server_default="", nullable=False),
        sa.Column("suggestion", sa.Text(), server_default="", nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.String(length=16), nullable=False),
        sa.Column("basis", sa.String(length=16), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("status", sa.String(length=16), server_default="open", nullable=False),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("possible_duplicate_of", sa.UUID(), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("ai_generation_id", sa.UUID(), nullable=True),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("basis IN ('confirmed', 'assumption')", name=op.f("ck_gaps_basis_valid")),
        sa.CheckConstraint(
            "category IN ('missing_requirement', 'missing_validation', 'missing_ui_state', 'missing_error_handling', 'inconsistent_requirement', 'conflicting_rule', 'missing_edge_case', 'cross_module_impact', 'security_permission', 'workflow_gap', 'data_consistency')",
            name=op.f("ck_gaps_category_valid"),
        ),
        sa.CheckConstraint("priority IN ('critical', 'high', 'medium', 'low')", name=op.f("ck_gaps_priority_valid")),
        sa.CheckConstraint(
            "status IN ('open', 'under_review', 'accepted', 'rejected', 'resolved')", name=op.f("ck_gaps_status_valid")
        ),
        sa.CheckConstraint("jsonb_array_length(evidence) > 0", name=op.f("ck_gaps_evidence_required")),
        sa.ForeignKeyConstraint(
            ["ai_generation_id"],
            ["ai_generations.id"],
            name=op.f("fk_gaps_ai_generation_id_ai_generations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_id"], ["gap_analyses.id"], name=op.f("fk_gaps_analysis_id_gap_analyses"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_gaps_created_by_users")),
        sa.ForeignKeyConstraint(
            ["module_id"], ["modules.id"], name=op.f("fk_gaps_module_id_modules"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["possible_duplicate_of"], ["gaps.id"], name=op.f("fk_gaps_possible_duplicate_of_gaps"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_gaps_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name=op.f("fk_gaps_reviewed_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gaps")),
    )
    op.create_index("ix_gaps_project_status", "gaps", ["project_id", "status"], unique=False)
    op.create_index("uq_gaps_project_key", "gaps", ["project_id", "key"], unique=True)
    op.create_table(
        "test_case_versions",
        sa.Column("test_case_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("module_id", sa.UUID(), nullable=True),
        sa.Column("title", sa.String(length=400), nullable=False),
        sa.Column("expected_result", sa.Text(), nullable=False),
        sa.Column("test_type", sa.String(length=16), nullable=False),
        sa.Column("priority", sa.String(length=16), server_default="medium", nullable=False),
        sa.Column("user_role", sa.String(length=120), nullable=True),
        sa.Column("preconditions", sa.Text(), server_default="", nullable=False),
        sa.Column("steps", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("source_refs", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("origin", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.String(length=16), nullable=True),
        sa.Column("change_reason", sa.String(length=500), nullable=True),
        sa.Column("ai_generation_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "priority IN ('critical', 'high', 'medium', 'low')", name=op.f("ck_test_case_versions_priority_valid")
        ),
        sa.CheckConstraint(
            "test_type IN ('positive', 'negative', 'boundary', 'equivalence', 'edge_case', 'ui', 'functional', 'api', 'integration', 'regression', 'permission', 'cross_module')",
            name=op.f("ck_test_case_versions_type_valid"),
        ),
        sa.CheckConstraint("title LIKE 'Verify that %%'", name=op.f("ck_test_case_versions_title_format")),
        sa.ForeignKeyConstraint(
            ["ai_generation_id"],
            ["ai_generations.id"],
            name=op.f("fk_test_case_versions_ai_generation_id_ai_generations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_test_case_versions_created_by_users")),
        sa.ForeignKeyConstraint(
            ["module_id"], ["modules.id"], name=op.f("fk_test_case_versions_module_id_modules"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_test_case_versions_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["test_case_id"],
            ["test_cases.id"],
            name=op.f("fk_test_case_versions_test_case_id_test_cases"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_case_versions")),
    )
    op.create_index(
        "ix_test_case_versions_project_module", "test_case_versions", ["project_id", "module_id"], unique=False
    )
    op.create_index(
        "uq_test_case_versions_case_version", "test_case_versions", ["test_case_id", "version"], unique=True
    )
    op.create_foreign_key(
        "fk_test_cases_current_version",
        "test_cases",
        "test_case_versions",
        ["current_version_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_test_cases_approved_version",
        "test_cases",
        "test_case_versions",
        ["approved_version_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_table(
        "design_components",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("screen_id", sa.UUID(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("type", sa.String(length=24), nullable=False),
        sa.Column("basis", sa.String(length=16), nullable=False),
        sa.Column("expected_behavior", sa.Text(), server_default="", nullable=False),
        sa.Column("user_actions", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("validations", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("edge_cases", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("missing_information", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "basis IN ('observed', 'inferred', 'unknown')", name=op.f("ck_design_components_basis_valid")
        ),
        sa.CheckConstraint(
            "type IN ('input', 'button', 'dropdown', 'date_picker', 'checkbox', 'radio', 'toggle', 'table', 'list', 'card', 'modal', 'bottom_sheet', 'navigation', 'tab', 'text', 'image', 'link', 'other')",
            name=op.f("ck_design_components_type_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_design_components_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["screen_id"],
            ["design_screens.id"],
            name=op.f("fk_design_components_screen_id_design_screens"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_design_components")),
    )
    op.create_index(op.f("ix_design_components_screen_id"), "design_components", ["screen_id"], unique=False)


def downgrade() -> None:
    op.drop_constraint("fk_test_cases_current_version", "test_cases", type_="foreignkey")
    op.drop_constraint("fk_test_cases_approved_version", "test_cases", type_="foreignkey")
    op.drop_index(op.f("ix_design_components_screen_id"), table_name="design_components")
    op.drop_table("design_components")
    op.drop_index("uq_test_case_versions_case_version", table_name="test_case_versions")
    op.drop_index("ix_test_case_versions_project_module", table_name="test_case_versions")
    op.drop_table("test_case_versions")
    op.drop_index("uq_gaps_project_key", table_name="gaps")
    op.drop_index("ix_gaps_project_status", table_name="gaps")
    op.drop_table("gaps")
    op.drop_index("ix_design_screens_project_position", table_name="design_screens")
    op.drop_table("design_screens")
    op.drop_index("uq_bug_reports_project_key", table_name="bug_reports")
    op.drop_index("ix_bug_reports_project_created", table_name="bug_reports")
    op.drop_table("bug_reports")
    op.drop_index("uq_test_cases_project_key", table_name="test_cases")
    op.drop_index("ix_test_cases_project_status", table_name="test_cases")
    op.drop_table("test_cases")
    op.drop_table("gap_analyses")
    op.drop_index("uq_test_suites_project_name", table_name="test_suites")
    op.drop_table("test_suites")
    op.drop_table("figma_files")
    op.drop_table("figma_connections")
    op.drop_index("ix_attachments_entity", table_name="attachments")
    op.drop_table("attachments")
