"""Request bodies for Phase 3 (designs, gaps, test cases, bugs). Responses are plain dicts built by services."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from ai_engine.prompts.design_analysis import ComponentType
from ai_engine.prompts.gap_analysis import Category
from ai_engine.prompts.test_case_generation import TestType

Priority = Literal["critical", "high", "medium", "low"]


def _lines(values: list[str]) -> list[str]:
    return [v.strip()[:1000] for v in values if v and v.strip()][:50]


class Versioned(BaseModel):
    id: uuid.UUID
    version: int = Field(ge=1, description="The version number the reviewer saw")


# ---- designs ------------------------------------------------------------------------------------


class FigmaConnectIn(BaseModel):
    token: str = Field(min_length=10, max_length=500, description="A Figma personal access token")


class FigmaFileIn(BaseModel):
    url: str = Field(min_length=10, max_length=2000)


class FigmaImportIn(BaseModel):
    node_ids: list[str] = Field(min_length=1, max_length=50)
    module_id: uuid.UUID | None = None


class AnalyzeScreensIn(BaseModel):
    screen_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class ComponentIn(BaseModel):
    id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    type: ComponentType
    basis: Literal["observed", "inferred", "unknown"]
    expected_behavior: str = Field(default="", max_length=5000)
    user_actions: list[str] = Field(default_factory=list, max_length=50)
    validations: list[str] = Field(default_factory=list, max_length=50)
    edge_cases: list[str] = Field(default_factory=list, max_length=50)
    missing_information: list[str] = Field(default_factory=list, max_length=50)

    _l = field_validator("user_actions", "validations", "edge_cases", "missing_information")(_lines)


class StatesIn(BaseModel):
    loading: Literal["shown", "not_shown", "unknown"]
    empty: Literal["shown", "not_shown", "unknown"]
    error: Literal["shown", "not_shown", "unknown"]


class ScreenUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    module_id: uuid.UUID | None = None
    summary: str | None = Field(default=None, max_length=5000)
    states: StatesIn | None = None
    flows: list[str] | None = Field(default=None, max_length=50)
    open_questions: list[str] | None = Field(default=None, max_length=50)
    components: list[ComponentIn] | None = Field(default=None, max_length=300)


# ---- gaps ---------------------------------------------------------------------------------------


class GapAnalysisIn(BaseModel):
    module_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    include_designs: bool = True
    instructions: str | None = Field(default=None, max_length=2000)


class GapUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10000)
    impact: str | None = Field(default=None, max_length=5000)
    suggestion: str | None = Field(default=None, max_length=5000)
    priority: Priority | None = None
    category: Category | None = None
    basis: Literal["confirmed", "assumption"] | None = None
    feature: str | None = Field(default=None, max_length=200)
    module_id: uuid.UUID | None = None
    status: Literal["open", "under_review", "accepted", "rejected", "resolved"] | None = None
    resolution_note: str | None = Field(default=None, max_length=2000)


class GapBulkIn(BaseModel):
    items: list[Versioned] = Field(min_length=1, max_length=500)
    status: Literal["open", "under_review", "accepted", "rejected", "resolved"]


# ---- test cases ---------------------------------------------------------------------------------


class TestCaseIn(BaseModel):
    title: str = Field(min_length=1, max_length=400)
    expected_result: str = Field(min_length=1, max_length=5000)
    module_id: uuid.UUID | None = None
    suite_id: uuid.UUID | None = None
    test_type: TestType = "functional"
    priority: Priority = "medium"
    user_role: str | None = Field(default=None, max_length=120)
    preconditions: str = Field(default="", max_length=5000)
    steps: list[str] = Field(default_factory=list, max_length=30)
    requirement_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20, description="Requirements it tests")

    _s = field_validator("steps")(_lines)


class TestCaseUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=400)
    expected_result: str | None = Field(default=None, min_length=1, max_length=5000)
    module_id: uuid.UUID | None = None
    suite_id: uuid.UUID | None = None
    test_type: TestType | None = None
    priority: Priority | None = None
    user_role: str | None = Field(default=None, max_length=120)
    preconditions: str | None = Field(default=None, max_length=5000)
    steps: list[str] | None = Field(default=None, max_length=30)
    requirement_ids: list[uuid.UUID] | None = Field(default=None, max_length=20, description="Replaces the links")
    change_reason: str | None = Field(default=None, max_length=500)


class GenerateIn(BaseModel):
    module_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    requirement_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    roles: list[str] = Field(default_factory=list, max_length=20)
    test_types: list[TestType] = Field(default_factory=list, max_length=12)
    include_gaps: bool = True
    max_count: int = Field(default=20, ge=1, le=100)
    suite_id: uuid.UUID | None = None
    instructions: str | None = Field(default=None, max_length=2000)


class TestCaseBulkIn(BaseModel):
    items: list[Versioned] = Field(min_length=1, max_length=500)
    status: Literal["approved", "rejected"]


class SuiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)


class ExportIn(BaseModel):
    format: Literal["xlsx", "csv", "pdf"]
    columns: Literal["default", "extended"] = "default"
    status: Literal["draft", "approved", "rejected"] | None = None
    module_id: uuid.UUID | None = None
    suite_id: uuid.UUID | None = None
    test_type: TestType | None = None
    q: str | None = Field(default=None, max_length=200)


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


# ---- bugs ---------------------------------------------------------------------------------------


class StepIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    basis: Literal["reported", "inferred"] = "reported"


class BugUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10000)
    environment: str | None = Field(default=None, max_length=2000)
    preconditions: list[StepIn] | None = Field(default=None, max_length=30)
    steps: list[StepIn] | None = Field(default=None, max_length=50)
    expected_result: str | None = Field(default=None, max_length=5000)
    actual_result: str | None = Field(default=None, max_length=5000)
    severity: Literal["blocker", "critical", "major", "minor", "trivial"] | None = None
    priority: Literal["P0", "P1", "P2", "P3"] | None = None
    suggested_root_cause: str | None = Field(default=None, max_length=5000)
    module_id: uuid.UUID | None = None
    needs_confirmation: list[str] | None = Field(default=None, max_length=10)
    style: Literal["professional", "bug_report"] | None = None
    status: Literal["draft", "final"] | None = None
