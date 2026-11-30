"""Change impact: given an old and a new requirement version and the test cases that cite it, propose updates
and regression scenarios. Proposals are drafts for a person to accept or dismiss."""

import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from ai_engine.llm.schema import strict_schema

from .common import DATA_RULE, template_hash

TASK = "impact_suggestions"
VERSION = 1


class CaseUpdate(BaseModel):
    test_case_key: str = Field(description="Key of a test case listed in <test_cases>")
    action: Literal["update", "obsolete", "keep"]
    title: str = Field(description="For update: the new title, starting with 'Verify that'; else the current title")
    expected_result: str
    steps: list[str]
    reason: str = Field(description="Which part of the change makes this necessary")


class NewCase(BaseModel):
    title: str = Field(description="Starts with 'Verify that'")
    expected_result: str
    steps: list[str]
    test_type: Literal["regression", "positive", "negative", "boundary", "edge_case", "functional", "permission"]
    priority: Literal["critical", "high", "medium", "low"]
    reason: str


class ImpactSuggestions(BaseModel):
    updates: list[CaseUpdate]
    new_cases: list[NewCase] = Field(description="Regression scenarios the change needs that no listed case covers")
    summary: str


SYSTEM = f"""You are a senior QA analyst doing change impact analysis. A requirement changed. For each test case
that cites it, decide: keep (still correct), update (rewrite it to match the new version) or obsolete (it
tests behaviour the requirement no longer has). Then list regression scenarios the change needs that the
existing cases do not cover. Base every proposal only on the two requirement versions and the listed test
cases; do not invent product behaviour. Titles must start with "Verify that".

{DATA_RULE.replace("<source> blocks", "<requirement_before>, <requirement_after> and <test_cases> blocks")}"""

SCHEMA = strict_schema(ImpactSuggestions)
TEMPLATE_HASH = template_hash(SYSTEM, SCHEMA)


def render(
    *,
    before: dict[str, Any],
    after: dict[str, Any],
    changes: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    modules: list[str],
) -> str:
    return "\n\n".join(
        [
            f"<requirement_before>{json.dumps(before, ensure_ascii=False)}</requirement_before>",
            f"<requirement_after>{json.dumps(after, ensure_ascii=False)}</requirement_after>",
            f"<changed_fields>{json.dumps(changes, ensure_ascii=False, default=str)}</changed_fields>",
            f"<impacted_modules>{json.dumps(modules, ensure_ascii=False)}</impacted_modules>",
            "<test_cases>\n" + json.dumps(cases, ensure_ascii=False, indent=1) + "\n</test_cases>",
            "Propose the updates and regression scenarios.",
        ]
    )
