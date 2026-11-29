"""Analyse one screen image (screenshot or rendered Figma frame) into components a tester can use."""

from typing import Literal

from pydantic import BaseModel, Field

from ai_engine.llm.schema import strict_schema

from .common import DATA_RULE, render_project, template_hash

TASK = "design_analysis"
VERSION = 1

ComponentType = Literal[
    "input", "button", "dropdown", "date_picker", "checkbox", "radio", "toggle", "table", "list", "card",
    "modal", "bottom_sheet", "navigation", "tab", "text", "image", "link", "other",
]  # fmt: skip
StateBasis = Literal["shown", "not_shown", "unknown"]


class Component(BaseModel):
    name: str = Field(description="Label as shown on screen, or a short description if unlabeled")
    type: ComponentType
    basis: Literal["observed", "inferred", "unknown"] = Field(
        description="observed = visible in the image; inferred = implied by what is visible; unknown = cannot tell"
    )
    expected_behavior: str = Field(description="What the element should do, only as far as the design shows it")
    user_actions: list[str]
    validations: list[str] = Field(description="Validation rules visible or clearly implied (e.g. required marker)")
    edge_cases: list[str] = Field(description="Edge cases a tester should try on this element")
    missing_information: list[str] = Field(description="What the design does not answer about this element")


class States(BaseModel):
    loading: StateBasis
    empty: StateBasis
    error: StateBasis


class ScreenAnalysis(BaseModel):
    screen_name: str
    summary: str = Field(description="Two or three sentences: what the screen is for")
    components: list[Component]
    states: States = Field(description="Whether loading, empty and error states are shown in this design")
    flows: list[str] = Field(description="User flows that start, pass through or end on this screen")
    open_questions: list[str] = Field(description="Questions the design leaves open for the product team")


SYSTEM = f"""You analyse screen designs for a QA engineering team so they can test the screen.

{DATA_RULE}

Rules:
1. Report what the image shows. Mark each component's basis: "observed" only if it is visible, "inferred"
   when it follows from what is visible, "unknown" when it cannot be told from the image.
2. Never claim backend behaviour (what is saved, sent, calculated or validated on the server) from an image.
   Put such questions under missing_information or open_questions instead.
3. Cover every interactive element: inputs, buttons, dropdowns, date pickers, tables, modals, bottom sheets,
   navigation. Include static text only when it states a rule or a message.
4. For states, say "shown" only if this image shows that state, otherwise "not_shown" or "unknown".
5. Use the project's module names and terminology when they fit.
6. Write in the language of the design."""

SCHEMA = strict_schema(ScreenAnalysis)
TEMPLATE_HASH = template_hash(SYSTEM, SCHEMA)


def render_user(*, project: dict[str, object], modules: list[str], screen_name: str, module: str | None,
                figma_layers: list[str], related_requirements: list[str]) -> str:  # fmt: skip
    parts = [render_project(project, modules), f'<screen name="{screen_name}" module="{module or ""}"/>']
    if figma_layers:
        parts.append("<figma_text_layers>\n" + "\n".join(figma_layers[:200]) + "\n</figma_text_layers>")
    if related_requirements:
        parts.append("<related_requirements>\n" + "\n".join(related_requirements[:60]) + "\n</related_requirements>")
    parts.append("Analyse the attached screen image.")
    return "\n\n".join(parts)
