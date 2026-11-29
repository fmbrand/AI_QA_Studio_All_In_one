"""Static checks on automation files before a person can approve them.

This is a second line of defence: the sandbox container is the real boundary. The checks keep generated or
edited code inside the contract the runner enforces (guarded fixtures, allowed hosts, E2E_* secrets only),
so a reviewer sees a problem before it runs instead of after.

shortcut: pattern checks, not a TypeScript parser; obfuscated code can slip past them, which is why the
container and human review stay mandatory. Upgrade to an AST check (ts-morph in the runner image) if
scripts start coming from less trusted sources."""

import posixpath
import re
from dataclasses import dataclass

MAX_FILES = 40
MAX_FILE_BYTES = 100_000
PATH_RE = re.compile(r"^(tests|pages|fixtures|data)/[A-Za-z0-9_\-.]+(/[A-Za-z0-9_\-.]+)*\.ts$")
SPEC_RE = re.compile(r"\.spec\.ts$")
IMPORT_RE = re.compile(
    r"""(?:^|[\s;])(import|export)\s+(type\s+)?([^'";]*?)\s*from\s*['"]([^'"]+)['"]"""
    r"""|(?:^|[\s;])import\s*['"]([^'"]+)['"]""",
    re.M,
)
TEST_TITLE_RE = re.compile(r"""\btest(?:\.(?:skip|fixme|fail|slow))?\(\s*(['"`])(.+?)\1""")
KEY_RE = re.compile(r"^(TC_\d+)\b")

FORBIDDEN = [
    (re.compile(r"\brequire\s*\("), "no_require", "require() is not allowed; use import"),
    (re.compile(r"\bimport\s*\("), "no_dynamic_import", "Dynamic import() is not allowed"),
    (
        re.compile(r"\beval\s*\(|\bnew\s+Function\b|\bconstructor\s*\[|\.constructor\s*\("),
        "no_eval",
        "Evaluating strings as code is not allowed",
    ),
    (
        re.compile(r"\bglobalThis\b|\bglobal\s*\.|\bmodule\s*\.|\b__dirname\b|\b__filename\b"),
        "no_globals",
        "Access to Node globals is not allowed",
    ),
    (re.compile(r"(?<![\w.])fetch\s*\("), "no_fetch", "Use the request fixture instead of global fetch"),
    (
        re.compile(r"\.(route|unroute|unrouteAll|routeFromHAR|routeWebSocket)\s*\("),
        "no_routing",
        "Network routing is reserved for the guarded fixtures",
    ),
    (
        re.compile(
            r"\b(newContext|newBrowserCDPSession|connectOverCDP|launch|launchPersistentContext|launchServer)\s*\("
        ),
        "no_new_browser",
        "Do not create browsers or contexts; use the provided page and context",
    ),
    (
        re.compile(r"\b(context|request|browser|playwright|page)\s*:\s*async\b"),
        "no_fixture_override",
        "Built-in fixtures (page, context, request, browser, playwright) cannot be redefined",
    ),
    (re.compile(r"\btest\.only\b|\bdescribe\.only\b"), "no_only", ".only would skip the rest of the suite"),
]
PROCESS_RE = re.compile(r"\bprocess\b(?:\s*\.\s*env\s*\.\s*([A-Za-z0-9_]+))?")


@dataclass
class Violation:
    path: str
    line: int
    rule: str
    message: str

    def as_dict(self) -> dict[str, object]:
        return {"path": self.path, "line": self.line, "rule": self.rule, "message": self.message}


def _line(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _strip_comments(text: str) -> str:
    """Blank out comments (keeping offsets) so commented-out code is not reported."""
    return re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: re.sub(r"[^\n]", " ", m.group()), text, flags=re.S)


def check(files: list[dict[str, str]]) -> list[dict[str, object]]:
    out: list[Violation] = []
    paths = {f["path"] for f in files}
    if len(files) > MAX_FILES:
        out.append(Violation("", 0, "too_many_files", f"At most {MAX_FILES} files per suite"))
    if len(paths) != len(files):
        out.append(Violation("", 0, "duplicate_path", "Two files have the same path"))
    if not any(SPEC_RE.search(p) and p.startswith("tests/") for p in paths):
        out.append(Violation("", 0, "no_tests", "The suite needs at least one tests/*.spec.ts file"))
    for f in files:
        path, text = f["path"], f["content"]
        if not PATH_RE.match(path) or ".." in path:
            out.append(Violation(path, 0, "bad_path", "Files must be tests/, pages/, fixtures/ or data/ *.ts"))
            continue
        if SPEC_RE.search(path) and not path.startswith("tests/"):
            out.append(Violation(path, 0, "bad_path", "Only files under tests/ may be .spec.ts"))
        if len(text.encode()) > MAX_FILE_BYTES:
            out.append(Violation(path, 0, "too_large", f"Files are limited to {MAX_FILE_BYTES // 1000} KB"))
        code = _strip_comments(text)
        for pattern, rule, message in FORBIDDEN:
            for m in pattern.finditer(code):
                out.append(Violation(path, _line(code, m.start()), rule, message))
        for m in PROCESS_RE.finditer(code):
            name = m.group(1)
            if not (name and name.startswith("E2E_")):
                out.append(
                    Violation(
                        path, _line(code, m.start()), "no_process", "Only process.env.E2E_* variables may be read"
                    )
                )
        for m in IMPORT_RE.finditer(code):
            type_only, names, spec = m.group(2), m.group(3) or "", m.group(4) or m.group(5)
            line = _line(code, m.start())
            if spec == "@studio/base":
                continue
            if spec == "@playwright/test":
                if not type_only and re.search(r"\btest\b", names):
                    out.append(
                        Violation(
                            path, line, "unguarded_test", 'Import test from "@studio/base", not "@playwright/test"'
                        )
                    )
                continue
            if spec.startswith("."):
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
                if target.startswith("..") or target.startswith("/"):
                    out.append(Violation(path, line, "bad_import", f"{spec} points outside the suite"))
                continue
            out.append(Violation(path, line, "bad_import", f'Importing "{spec}" is not allowed'))
        if SPEC_RE.search(path) and "@studio/base" not in code:
            out.append(Violation(path, 0, "unguarded_test", 'Spec files must import test from "@studio/base"'))
    return [v.as_dict() for v in out]


def test_titles(files: list[dict[str, str]]) -> list[tuple[str, str]]:
    """(file, title) for every test in the spec files."""
    return [
        (f["path"], m.group(2))
        for f in files
        if SPEC_RE.search(f["path"])
        for m in TEST_TITLE_RE.finditer(_strip_comments(f["content"]))
    ]


def covered_keys(files: list[dict[str, str]]) -> set[str]:
    return {k.group(1) for _, title in test_titles(files) if (k := KEY_RE.match(title))}
