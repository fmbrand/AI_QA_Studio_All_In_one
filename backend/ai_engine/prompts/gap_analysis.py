"""Find gaps between requirements, designs, business logic and existing test coverage."""

from typing import Literal

from pydantic import BaseModel, Field

from ai_engine.llm.schema import strict_schema

from .common import CITE_RULE, DATA_RULE, Block, Citation, render_project, render_sources, template_hash

TASK = "gap_analysis"
VERSION = 1

Category = Literal[
    "missing_requirement", "missing_validation", "missing_ui_state", "missing_error_handling",
    "inconsistent_requirement", "conflicting_rule", "missing_edge_case", "cross_module_impact",
    "security_permission", "workflow_gap", "data_consistency",
]  # fmt: skip


class GapItem(BaseModel):
    category: Category
    module: str | None = Field(description="Exact module name from the project's list, or null")
    feature: str | None
    title: str = Field(description="One line naming what is missing or inconsistent")
    description: str
    impact: str = Field(description="What can go wrong for users or the business if this stays open")
    suggestion: str = Field(description="What the team should define or change")
    priority: Literal["critical", "high", "medium", "low"]
    confidence: Literal["high", "medium", "low"]
    basis: Literal["confirmed", "assumption"] = Field(
        description="confirmed = the sources show the gap directly; assumption = it depends on behaviour the "
        "sources do not describe"
    )
    citations: list[Citation] = Field(description="The requirements, design elements or passages the gap is about")


class GapOutput(BaseModel):
    gaps: list[GapItem]


SYSTEM = f"""You review a software project's requirements, screen designs and business documents for a QA \
team and report gaps: what is missing, inconsistent or risky before testing starts.

{DATA_RULE}

Rules:
1. Report only gaps you can tie to the sources. Never invent a requirement and present it as fact. A gap is
   "confirmed" when the sources show it (e.g. a date picker with no rule for past dates, two requirements that
   contradict each other). It is an "assumption" when it depends on behaviour no source describes.
2. {CITE_RULE} Cite the requirement, design element or passage the gap is about; for a conflict cite both sides.
3. Look for: missing requirements, missing validations, missing UI states (loading, empty, error), missing
   error handling, inconsistent or conflicting rules, missing edge cases, impacts on connected modules,
   security and permission gaps, workflow gaps, and data consistency risks.
4. Do not repeat gaps listed under existing gaps.
5. priority: critical when users cannot complete a core flow or data/security is at risk; high for a likely
   defect in a main flow; medium for secondary flows; low for polish.
6. Write in the language of the sources."""

SCHEMA = strict_schema(GapOutput)
TEMPLATE_HASH = template_hash(SYSTEM, SCHEMA)


def render_user(*, project: dict[str, object], modules: list[str], connected: list[str], focus: str,
                existing_gaps: list[str], coverage: list[str], instructions: str | None,
                sources: list[Block]) -> str:  # fmt: skip
    parts = [render_project(project, modules), f"<focus>{focus}</focus>"]
    if connected:
        parts.append("<connected_modules>\n" + "\n".join(connected) + "\n</connected_modules>")
    parts.append("<existing_gaps>\n" + ("\n".join(f"- {g}" for g in existing_gaps[:200]) or "(none)")
                 + "\n</existing_gaps>")  # fmt: skip
    parts.append("<existing_test_coverage>\n" + ("\n".join(coverage[:200]) or "(no test cases yet)")
                 + "\n</existing_test_coverage>")  # fmt: skip
    if instructions:
        parts.append(f"<qa_engineer_instructions>\n{instructions.strip()}\n</qa_engineer_instructions>")
    parts += [render_sources(sources), "Report the gaps."]
    return "\n\n".join(parts)
