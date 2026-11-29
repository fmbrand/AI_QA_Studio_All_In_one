"""File exports: test cases (XLSX, CSV, PDF) and bug reports (Markdown in two styles)."""

import csv
import io
from typing import Any

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

DEFAULT_COLUMNS = ("TC ID", "Module", "Title", "Expected Result")
EXTRA_COLUMNS = ("Type", "Priority", "Status", "Version", "Sources")


def test_case_rows(cases: list[dict[str, Any]], modules: dict[Any, str], extended: bool) -> list[list[str]]:
    rows = []
    for c in cases:
        v = c["current"]
        row = [c["key"], modules.get(v["module_id"], ""), v["title"], v["expected_result"]]
        if extended:
            refs = ", ".join(
                r.get("key") or r.get("component") or r.get("document_title", "") for r in v["source_refs"]
            )
            row += [v["test_type"], v["priority"], c["status"], str(c["current_version_no"]), refs]
        rows.append(row)
    return rows


def to_csv(header: list[str], rows: list[list[str]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    # Neutralise spreadsheet formulas in user/AI text (CSV injection).
    writer.writerows([[("'" + v) if v[:1] in ("=", "+", "-", "@") else v for v in row] for row in rows])
    return out.getvalue().encode("utf-8-sig")


def to_xlsx(header: list[str], rows: list[list[str]], title: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Test cases"
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([("'" + v) if v[:1] in ("=", "+", "-", "@") else v for v in row])
    widths = {"TC ID": 10, "Module": 18, "Title": 60, "Expected Result": 50, "Sources": 30}
    for i, name in enumerate(header, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = widths.get(name, 12)
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    wb.properties.title = title
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_pdf(header: list[str], rows: list[list[str]], title: str) -> bytes:
    pdf = FPDF(orientation="L", format="A4")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 9, _latin(title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=8)
    weights = {"TC ID": 1.1, "Module": 1.6, "Title": 5, "Expected Result": 4.2, "Sources": 2.5}
    total = sum(weights.get(h, 1.2) for h in header)
    widths = [pdf.epw * weights.get(h, 1.2) / total for h in header]
    with pdf.table(col_widths=widths, text_align="LEFT", first_row_as_headings=True) as table:
        table.row([_latin(h) for h in header])
        for r in rows:
            table.row([_latin(v) for v in r])
    return bytes(pdf.output())


def _latin(text: str) -> str:
    # shortcut: core PDF fonts are Latin-1; non-Latin scripts are replaced. Embed a TTF font when needed.
    return text.encode("latin-1", "replace").decode("latin-1")


def bug_markdown(bug: dict[str, Any], module: str, style: str) -> str:
    def lines(items: list[dict[str, str]]) -> str:
        return "\n".join(f"{i}. {s['text']}" + (" _(inferred)_" if s["basis"] == "inferred" else "")
                         for i, s in enumerate(items, start=1)) or "_None given_"  # fmt: skip

    confirm = bug["needs_confirmation"]
    flag = lambda field: " ⚠ needs confirmation" if field in confirm else ""  # noqa: E731
    if style == "bug_report":
        out = [f"**[{bug['key']}] {bug['title']}**", "",
               f"Severity: {bug['severity'] or '-'} | Priority: {bug['priority'] or '-'} | Module: {module or '-'}",
               f"Environment{flag('environment')}: {bug['environment'] or '-'}", "",
               f"Preconditions{flag('preconditions')}:", lines(bug["preconditions"]), "",
               f"Steps to reproduce{flag('steps')}:", lines(bug["steps"]), "",
               f"Expected{flag('expected_result')}: {bug['expected_result']}",
               f"Actual{flag('actual_result')}: {bug['actual_result']}"]  # fmt: skip
    else:
        out = [f"# {bug['key']}: {bug['title']}", "", bug["description"], "",
               f"- **Severity:** {bug['severity'] or '-'}", f"- **Priority:** {bug['priority'] or '-'}",
               f"- **Module:** {module or '-'}", f"- **Environment{flag('environment')}:** {bug['environment'] or '-'}",
               "", f"## Preconditions{flag('preconditions')}", lines(bug["preconditions"]),
               "", f"## Steps to reproduce{flag('steps')}", lines(bug["steps"]),
               "", f"## Expected result{flag('expected_result')}", bug["expected_result"],
               "", f"## Actual result{flag('actual_result')}", bug["actual_result"]]  # fmt: skip
    if bug["suggested_root_cause"]:
        out += ["", "Suggested root cause (based on cited evidence):", bug["suggested_root_cause"]]
    if bug["attachments"]:
        out += ["", "Evidence: " + ", ".join(a["filename"] for a in bug["attachments"])]
    return "\n".join(out) + "\n"
