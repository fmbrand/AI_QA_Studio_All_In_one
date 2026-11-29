"""Phase 4 prompts: Playwright script generation, script explanation, failure analysis and the explore agent."""

import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from ai_engine.llm.schema import strict_schema

from .common import DATA_RULE, template_hash

# ---- script generation ---------------------------------------------------------------------------

GEN_TASK = "automation_generation"
GEN_VERSION = 1


class ScriptFile(BaseModel):
    path: str = Field(description="tests/<name>.spec.ts, pages/<Name>.ts, fixtures/<name>.ts or data/<name>.ts")
    content: str = Field(description="Complete TypeScript file content")


class TestMap(BaseModel):
    test_case_key: str = Field(description="The TC key, e.g. TC_001")
    test_title: str = Field(description="The Playwright test title; it must start with the TC key")


class GeneratedSuite(BaseModel):
    files: list[ScriptFile]
    test_map: list[TestMap]
    assumptions: list[str] = Field(description="Locators, data or flows you could not confirm from the sources")


GEN_SYSTEM = f"""You are a senior QA automation engineer. Write a Playwright Test suite in TypeScript for the
approved test cases given, using the Page Object Model.

{DATA_RULE}

Hard rules (scripts that break them cannot be approved):
1. Import test and expect only from "@studio/base":  import {{ test, expect }} from "@studio/base";
   Types may come from Playwright:  import type {{ Page, Locator }} from "@playwright/test";
   Other imports must be relative paths to files in this suite. No Node modules (fs, child_process, http...).
2. Navigate with relative paths (page.goto("/login")); the base URL is configured for you.
3. Credentials and other secrets come only from process.env.E2E_* variables listed in <environment>.
   Never write a secret value into the code.
4. Do not create browsers or contexts, do not call page.route/context.route, and do not use eval,
   require, dynamic import or global fetch. For API setup and teardown use the `request` fixture with
   relative URLs.
5. One test per test case. Each test title starts with the TC key and the test case title, e.g.
   test("TC_001 Verify that a customer can sign in", ...). Assertions must check the expected result.

Structure:
- pages/<Screen>Page.ts: a class per screen with readonly Locator fields and action methods.
- Prefer user-facing locators: getByRole, getByLabel, getByPlaceholder, getByText; getByTestId only when a
  test id is known. Use the locator hints and explored locators provided; when a locator is a guess, add a
  `// TODO: confirm locator` comment and list it under assumptions.
- data/<name>.ts for test data; fixtures/<name>.ts for reusable fixtures built with test.extend from
  "@studio/base" (do not redefine page, context, request, browser or playwright).
- Keep tests independent; no test.only."""

GEN_SCHEMA = strict_schema(GeneratedSuite)
GEN_TEMPLATE_HASH = template_hash(GEN_SYSTEM, GEN_SCHEMA)


def render_generation(
    *,
    project: dict[str, Any],
    environment: dict[str, Any],
    test_cases: list[dict[str, Any]],
    screens: list[dict[str, Any]],
    explored: list[dict[str, Any]],
    instructions: str | None,
) -> str:
    parts = [
        f"<project>{json.dumps(project, ensure_ascii=False)}</project>",
        f"<environment>{json.dumps(environment, ensure_ascii=False)}</environment>",
        "<test_cases>\n" + json.dumps(test_cases, ensure_ascii=False, indent=1) + "\n</test_cases>",
        '<source kind="design">\n' + json.dumps(screens, ensure_ascii=False, indent=1) + "\n</source>",
        '<source kind="explored_locators">\n' + json.dumps(explored, ensure_ascii=False, indent=1) + "\n</source>",
    ]
    if instructions:
        parts.append(f"<instructions>{instructions}</instructions>")
    parts.append("Write the suite.")
    return "\n\n".join(parts)


# ---- explanation ---------------------------------------------------------------------------------

EXPLAIN_TASK = "automation_explanation"
EXPLAIN_VERSION = 1


class TestExplanation(BaseModel):
    title: str
    what_it_checks: str
    steps: list[str]


class LocatorAdvice(BaseModel):
    file: str
    current: str = Field(description="The locator as written")
    suggested: str = Field(description="A more stable locator")
    reason: str


class Explanation(BaseModel):
    summary: str
    tests: list[TestExplanation]
    risks: list[str] = Field(description="Flakiness, missing waits, hard-coded data, weak assertions")
    locator_improvements: list[LocatorAdvice]
    fixture_suggestions: list[str]


EXPLAIN_SYSTEM = f"""You review Playwright TypeScript suites for QA engineers. Explain in plain language what each
test does and checks, then point out risks and locator improvements. Only describe what the code does;
do not invent behaviour of the application.

{DATA_RULE.replace("<source> blocks", "<file> blocks")}"""

EXPLAIN_SCHEMA = strict_schema(Explanation)
EXPLAIN_TEMPLATE_HASH = template_hash(EXPLAIN_SYSTEM, EXPLAIN_SCHEMA)


def render_files(files: list[dict[str, str]], limit: int = 60_000) -> str:
    out, used = [], 0
    for f in files:
        body = f["content"][: max(0, limit - used)]
        used += len(body)
        out.append(f'<file path="{f["path"]}">\n{body}\n</file>')
    return "\n".join(out)


# ---- failure analysis ----------------------------------------------------------------------------

FAILURE_TASK = "automation_failure_analysis"
FAILURE_VERSION = 1

Category = Literal["app_defect", "script_defect", "locator", "test_data", "environment", "timing", "unknown"]


class Evidence(BaseModel):
    source: Literal["error", "snapshot", "code"] = Field(description="Which block the quote comes from")
    quote: str = Field(description="Text copied exactly from that block")


class CodeChange(BaseModel):
    file: str
    before: str = Field(description="Exact lines to replace")
    after: str


class FailureAnalysis(BaseModel):
    category: Category
    summary: str = Field(description="One sentence")
    explanation: str
    evidence: list[Evidence] = Field(description="Quotes that support the diagnosis; claims without them are dropped")
    suggested_fix: str
    code_change: CodeChange | None
    locator_suggestions: list[LocatorAdvice]
    likely_app_bug: bool = Field(description="True only when the evidence shows the application misbehaving")
    confidence: Literal["high", "medium", "low"]


FAILURE_SYSTEM = f"""You diagnose failed Playwright tests. You get the error, the page snapshot at the moment of
failure (accessibility tree), the screenshot, the test code and the test case it automates.

{DATA_RULE.replace("<source> blocks", "<error>, <snapshot> and <file> blocks")}

Decide whether the failure is an application defect, a script defect, a wrong or brittle locator, bad test
data, an environment problem (unreachable, auth, config) or timing. Quote the exact lines that show it.
Say "unknown" when the evidence does not settle it. Suggest a concrete fix; propose a code change only for
script, locator, data or timing problems. Set likely_app_bug only when the snapshot or error shows the
application doing something other than the expected result."""

FAILURE_SCHEMA = strict_schema(FailureAnalysis)
FAILURE_TEMPLATE_HASH = template_hash(FAILURE_SYSTEM, FAILURE_SCHEMA)


def render_failure(
    *, test_title: str, test_case: dict[str, Any] | None, error: str, snapshot: str, files: list[dict[str, str]]
) -> str:
    return "\n\n".join(
        [
            f"<test>{test_title}</test>",
            f"<test_case>{json.dumps(test_case, ensure_ascii=False)}</test_case>" if test_case else "<test_case/>",
            f"<error>\n{error}\n</error>",
            f"<snapshot>\n{snapshot or '(none captured)'}\n</snapshot>",
            render_files(files, limit=40_000),
            "Diagnose the failure.",
        ]
    )


# ---- explore agent -------------------------------------------------------------------------------

EXPLORE_TASK = "automation_explore_step"
EXPLORE_VERSION = 1


class ToolCall(BaseModel):
    tool: str = Field(description="One of the tool names in <tools>")
    arguments_json: str = Field(description="The tool arguments as a JSON object string")
    reason: str = Field(description="Why this step, shown to the person approving it")


class Finding(BaseModel):
    page: str = Field(description="Page path or title")
    element: str = Field(description="What the element is, e.g. 'Sign in button'")
    locator: str = Field(
        description="Recommended Playwright locator, e.g. page.getByRole('button', { name: 'Sign in' })"
    )
    note: str


class ExploreStep(BaseModel):
    done: bool = Field(description="True when the goal is reached or cannot be reached")
    action: ToolCall | None = Field(description="The next tool call; null when done")
    findings: list[Finding] = Field(description="New locators learned from the latest snapshot")
    summary: str = Field(description="What you have learned so far, for the QA engineer")


EXPLORE_SYSTEM = f"""You explore a web application in a sandboxed browser through Playwright MCP tools, to learn its
pages and the most stable locators for automation. Work one tool call at a time.

{DATA_RULE.replace("<source> blocks", "<snapshot> and <result> blocks")}

Rules:
- Use only the tools listed. Element references (ref=...) come from the latest snapshot.
- Take a snapshot after navigating or acting. Record findings as Playwright locators that use roles,
  labels and visible names (getByRole, getByLabel, getByText), not refs or CSS.
- Clicking, typing, selecting and submitting need a person's approval; explain each in `reason`.
  Never submit payments, delete data, or change settings. Type credentials only as given in <credentials>
  placeholders; never invent them.
- Stay within the goal. Finish (done = true) when it is reached, blocked, or after a few unproductive steps."""

EXPLORE_SCHEMA = strict_schema(ExploreStep)
EXPLORE_TEMPLATE_HASH = template_hash(EXPLORE_SYSTEM, EXPLORE_SCHEMA)


def render_explore(
    *,
    goal: str,
    start_url: str,
    tools: list[dict[str, Any]],
    history: list[dict[str, Any]],
    snapshot: str,
    secret_names: list[str],
    step: int,
    max_steps: int,
) -> str:
    return "\n\n".join(
        [
            f"<goal>{goal}</goal>",
            f"<start_url>{start_url}</start_url>",
            f"<step>{step} of {max_steps}</step>",
            "<tools>\n" + json.dumps(tools, ensure_ascii=False) + "\n</tools>",
            "<credentials>Available as placeholders the server fills in: "
            + (", ".join(f"{{{{{n}}}}}" for n in secret_names) or "(none)")
            + "</credentials>",
            "<history>\n" + json.dumps(history, ensure_ascii=False, indent=1) + "\n</history>",
            f"<snapshot>\n{snapshot or '(no snapshot yet)'}\n</snapshot>",
            "Choose the next step.",
        ]
    )
