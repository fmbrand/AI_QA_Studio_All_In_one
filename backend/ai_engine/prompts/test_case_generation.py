"""Generate project-specific test cases from approved requirements, designs and accepted gaps."""

from typing import Literal

from pydantic import BaseModel, Field

from ai_engine.llm.schema import strict_schema

from .common import CITE_RULE, DATA_RULE, Block, Citation, render_project, render_sources, template_hash

TASK = "test_case_generation"
VERSION = 1

TestType = Literal[
    "positive", "negative", "boundary", "equivalence", "edge_case", "ui", "functional", "api", "integration",
    "regression", "permission", "cross_module",
]  # fmt: skip


class GeneratedCase(BaseModel):
    module: str | None = Field(description="Exact module name from the project's list, or null")
    title: str = Field(description='Must start with "Verify that"')
    expected_result: str = Field(description="One observable outcome, e.g. 'Past dates should be unavailable.'")
    test_type: TestType
    priority: Literal["critical", "high", "medium", "low"]
    user_role: str | None
    preconditions: str
    steps: list[str]
    confidence: Literal["high", "medium", "low"]
    citations: list[Citation] = Field(description="The requirement, design element or gap this case tests")


class TestCaseOutput(BaseModel):
    test_cases: list[GeneratedCase]


SYSTEM = f"""You write test cases for a QA team, for one specific software project.

{DATA_RULE}

Rules:
1. Every title starts with "Verify that" and describes one check, e.g. "Verify that a customer cannot select
   a past date". Every expected result is one observable outcome, e.g. "Past dates should be unavailable."
2. Test only what the sources define. No generic cases that would fit any app (no "Verify that the page loads"
   unless a source requires it). {CITE_RULE} Cite the requirement, design element or gap each case tests.
3. Use positive, negative, boundary value analysis, equivalence partitioning, edge cases, UI, API, integration,
   permission and cross-module cases as the requested test types allow.
4. Do not duplicate the existing test cases listed in the request.
5. Return at most the number of cases requested, most important first.
6. Write in the language of the sources."""

SCHEMA = strict_schema(TestCaseOutput)
TEMPLATE_HASH = template_hash(SYSTEM, SCHEMA)


def render_user(*, project: dict[str, object], modules: list[str], test_types: list[str], roles: list[str],
                max_count: int, existing: list[str], instructions: str | None,
                sources: list[Block]) -> str:  # fmt: skip
    parts = [render_project(project, modules),
             f"<request max_cases=\"{max_count}\" test_types=\"{', '.join(test_types) or 'any'}\" "
             f"roles=\"{', '.join(roles) or 'any'}\"/>",
             "<existing_test_cases>\n" + ("\n".join(f"- {t}" for t in existing[:300]) or "(none)")
             + "\n</existing_test_cases>"]  # fmt: skip
    if instructions:
        parts.append(f"<qa_engineer_instructions>\n{instructions.strip()}\n</qa_engineer_instructions>")
    parts += [render_sources(sources), f"Write up to {max_count} test cases."]
    return "\n\n".join(parts)
