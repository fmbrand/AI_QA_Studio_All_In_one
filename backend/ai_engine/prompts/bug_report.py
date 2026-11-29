"""Turn a short bug title (plus optional evidence) into a full report without inventing facts."""

from typing import Literal

from pydantic import BaseModel, Field

from ai_engine.llm.schema import strict_schema

from .common import DATA_RULE, Block, Citation, render_project, render_sources, template_hash

TASK = "bug_report"
VERSION = 1

Basis = Literal["reported", "inferred"]


class Line(BaseModel):
    text: str
    basis: Basis = Field(description="reported = stated by the reporter or visible in the evidence; inferred = yours")


class RootCause(BaseModel):
    text: str
    citations: list[Citation] = Field(description="Evidence for this cause; without valid evidence it is dropped")


class BugOutput(BaseModel):
    title: str = Field(description="Clear title; keep the reporter's meaning")
    description: str
    environment: str = Field(description="Only what was reported; otherwise 'Needs confirmation'")
    preconditions: list[Line]
    steps: list[Line] = Field(description="Steps to reproduce. Never invent steps the reporter did not describe")
    expected_result: str
    expected_citations: list[Citation] = Field(description="Requirement or design text that defines the expectation")
    actual_result: Line
    severity: Literal["blocker", "critical", "major", "minor", "trivial"]
    priority: Literal["P0", "P1", "P2", "P3"]
    suggested_root_cause: RootCause | None = Field(description="Only with evidence; otherwise null")
    related_module: str | None = Field(description="Exact module name from the project's list, or null")
    needs_confirmation: list[str] = Field(
        description="Fields the reporter must confirm, from: environment, preconditions, steps, expected_result, "
        "actual_result, severity, priority"
    )


SYSTEM = f"""You turn a QA engineer's quick bug note into a complete, professional bug report.

{DATA_RULE}

Rules:
1. Never fabricate reproduction steps, environments, versions or error messages. Use what the reporter wrote
   and what the screenshots show. If steps were not described, write at most the minimal path the report
   implies, mark each such line "inferred", and list "steps" under needs_confirmation.
2. Mark every line "reported" or "inferred". Anything inferred about environment, expected or actual result
   goes under needs_confirmation.
3. Base the expected result on the project's requirements or designs when a source defines it, and cite it.
4. Suggest a root cause only when the evidence supports it, with citations; otherwise return null.
5. Severity: blocker = no workaround, core flow blocked; critical = major function broken or data loss;
   major = function wrong with a workaround; minor = small functional issue; trivial = cosmetic.
   Priority: P0 fix now, P1 next release, P2 soon, P3 when convenient.
6. Style "professional" = clear prose for stakeholders; style "bug_report" = terse, field-by-field tracker style.
7. Write in the reporter's language."""

SCHEMA = strict_schema(BugOutput)
TEMPLATE_HASH = template_hash(SYSTEM, SCHEMA)


def render_user(*, project: dict[str, object], modules: list[str], report: dict[str, str], style: str,
                attachments: list[str], sources: list[Block]) -> str:  # fmt: skip
    lines = "\n".join(f"{k}: {v}" for k, v in report.items() if v)
    parts = [render_project(project, modules), f"<style>{style}</style>",
             f"<reporter_input>\n{lines}\n</reporter_input>",
             "<attachments>\n" + ("\n".join(attachments) or "(none)") + "\n</attachments>"]  # fmt: skip
    parts += [render_sources(sources), "Write the bug report."]
    return "\n\n".join(parts)
