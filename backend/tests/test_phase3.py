"""Phase 3: Figma Analyzer, Gap Analysis, Test Case Generator and Bug Report Generator (scripted model)."""

import csv
import io
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from ai_engine.llm.base import LLMError, LLMRequest
from ai_engine.llm.fake import ScriptedProvider
from app.integrations import figma
from app.models import AIGeneration, FigmaConnection
from app.services import ai_runtime
from app.worker.runner import run_pending
from tests.conftest import Api, add_member, create_project, register
from tests.files import make_png

PNG = make_png("Checkout")
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


def sources(request: LLMRequest) -> dict[str, tuple[str, str]]:
    """{source id: (kind, text)} from the prompt."""
    return {
        sid: (kind, text)
        for sid, kind, text in re.findall(
            r'<source id="(\w+)" kind="(\w+)" label="[^"]*">\n(.*?)\n</source>', request.user, flags=re.S
        )
    }


def first(request: LLMRequest, kind: str) -> tuple[str, str]:
    sid, (_, text) = next((k, v) for k, v in sources(request).items() if v[0] == kind)
    return sid, text


def cite(sid: str, text: str) -> list[dict[str, str]]:
    return [{"source_id": sid, "quote": text.split("\n")[0][:120]}]


def screen_reply(name: str = "Booking checkout") -> dict[str, Any]:
    comp = {
        "name": "Pay now",
        "type": "button",
        "basis": "observed",
        "expected_behavior": "Starts payment",
        "user_actions": ["Tap"],
        "validations": [],
        "edge_cases": ["Double tap"],
        "missing_information": ["What happens when payment fails"],
    }
    hidden = {
        **comp,
        "name": "Coupon validation",
        "type": "input",
        "basis": "unknown",
        "expected_behavior": "",
        "missing_information": ["Rules for expired coupons"],
    }
    return {
        "screen_name": name,
        "summary": "Pay for a booking.",
        "components": [comp, hidden],
        "states": {"loading": "not_shown", "empty": "unknown", "error": "not_shown"},
        "flows": ["Booking → Checkout → Confirmation"],
        "open_questions": ["Is the coupon optional?"],
    }


def module(api: Api, pid: str, name: str) -> str:
    return api.post(f"/api/v1/projects/{pid}/modules", json={"name": name}).json()["data"]["id"]


def approved_requirement(api: Api, pid: str, title: str, module_id: str | None = None) -> dict[str, Any]:
    base = f"/api/v1/projects/{pid}/requirements"
    req = api.post(
        base,
        json={
            "type": "functional",
            "title": title,
            "module_id": module_id,
            "description": f"{title}. Defined by the product team.",
        },
    ).json()["data"]
    return api.post(f"{base}/{req['id']}/approve", headers={"If-Match": '"1"'}).json()["data"]


# ---- Figma Analyzer -----------------------------------------------------------------------------


@pytest.fixture
def fake_figma(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    calls: dict[str, Any] = {}
    monkeypatch.setattr(figma, "me", lambda token: calls.setdefault("token", token) and "designer")
    monkeypatch.setattr(
        figma,
        "file_frames",
        lambda token, key: (
            "Booking app",
            "2026-11-01T00:00:00Z",
            [
                {"node_id": "1:2", "name": "Checkout", "page": "Flows"},
                {"node_id": "1:3", "name": "Empty cart", "page": "Flows"},
            ],
        ),
    )
    monkeypatch.setattr(figma, "render_png", lambda token, key, ids: {i: PNG for i in ids})
    monkeypatch.setattr(figma, "text_layers", lambda token, key, ids: {i: ["Pay now", "Apply coupon"] for i in ids})
    return calls


def test_figma_connect_stores_the_token_encrypted(
    owner: Api, project: dict[str, Any], client: TestClient, fake_figma: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    engineer = register(client, "eng@example.com")
    add_member(owner, pid, engineer, "qa_engineer")
    token = "figd_secret_token_123"
    assert engineer.post(f"/api/v1/projects/{pid}/figma/connect", json={"token": token}).status_code == 403
    res = owner.post(f"/api/v1/projects/{pid}/figma/connect", json={"token": token})
    assert res.status_code == 200 and res.json()["data"]["handle"] == "designer"
    assert token not in res.text and token not in owner.get(f"/api/v1/projects/{pid}/figma").text
    with session_factory() as db:
        stored = db.execute(select(FigmaConnection.token_encrypted)).scalar_one()
        assert token not in stored, "the token is encrypted at rest"


def test_figma_import_without_ai_stores_frames_pending(
    owner: Api, project: dict[str, Any], fake_figma: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    assert (
        owner.post(
            f"/api/v1/projects/{pid}/figma/files", json={"url": "https://www.figma.com/design/AbCdEf123456/x"}
        ).status_code
        == 409
    )  # not connected
    owner.post(f"/api/v1/projects/{pid}/figma/connect", json={"token": "figd_secret_token_123"})
    file = owner.post(
        f"/api/v1/projects/{pid}/figma/files", json={"url": "https://www.figma.com/design/AbCdEf123456/Booking"}
    ).json()["data"]
    assert [f["name"] for f in file["frames"]] == ["Checkout", "Empty cart"]
    bad = owner.post(f"/api/v1/projects/{pid}/figma/files/{file['id']}/import", json={"node_ids": ["9:9"]})
    assert bad.status_code == 422
    owner.post(f"/api/v1/projects/{pid}/figma/files/{file['id']}/import", json={"node_ids": ["1:2", "1:3"]})
    run_pending(session_factory)
    screens = owner.get(f"/api/v1/projects/{pid}/design-screens").json()["data"]
    assert [(s["name"], s["source"], s["status"]) for s in screens] == [
        ("Checkout", "figma", "pending"),
        ("Empty cart", "figma", "pending"),
    ]
    url = f"/api/v1/projects/{pid}/design-screens/{screens[0]['id']}"
    manual = {"name": "Pay now", "type": "button", "basis": "observed"}
    edited = owner.patch(url, json={"components": [manual]}, headers={"If-Match": '"1"'}).json()["data"]
    assert edited["status"] == "draft", "with no model, an analysis written by hand can still be reviewed"
    assert owner.post(f"{url}/approve", headers={"If-Match": '"2"'}).json()["data"]["status"] == "approved"


def test_figma_import_analyzes_with_images_and_text_layers(
    owner: Api, project: dict[str, Any], fake_figma: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    provider = ScriptedProvider([screen_reply("Checkout")])
    ai_runtime.set_llm_provider(provider)
    owner.post(f"/api/v1/projects/{pid}/figma/connect", json={"token": "figd_secret_token_123"})
    file = owner.post(
        f"/api/v1/projects/{pid}/figma/files", json={"url": "https://www.figma.com/file/AbCdEf123456/x"}
    ).json()["data"]
    job = owner.post(f"/api/v1/projects/{pid}/figma/files/{file['id']}/import", json={"node_ids": ["1:2"]}).json()[
        "data"
    ]
    run_pending(session_factory)
    assert owner.get(f"/api/v1/jobs/{job['id']}").json()["data"]["result"]["analyzed"] == 1
    assert provider.requests[0].images and provider.requests[0].images[0][0] == "image/png"
    assert "Apply coupon" in provider.requests[0].user, "Figma text layers are sent with the image"


def test_screenshot_upload_analysis_review_and_edit(owner: Api, project: dict[str, Any], session_factory: Any) -> None:
    pid = project["id"]
    base = f"/api/v1/projects/{pid}/design-screens"
    pdf = owner.post(base, files=[("files", ("spec.pdf", b"%PDF-1.4\n"))])
    assert pdf.status_code == 415, "only images are accepted as screens"
    ai_runtime.set_llm_provider(ScriptedProvider([screen_reply(), LLMError("declined", retryable=False)]))
    up = owner.post(base, files=[("files", ("IMG_2041.png", PNG)), ("files", ("second.png", make_png("Two")))]).json()
    assert [s["position"] for s in up["data"]["screens"]] == [1, 2], "upload order is kept"
    run_pending(session_factory)
    screens = {s["filename"]: s for s in owner.get(base).json()["data"]}
    first_s, second_s = screens["IMG_2041.png"], screens["second.png"]
    assert first_s["name"] == "Booking checkout", "a camera file name is replaced by the analysed screen name"
    assert first_s["status"] == "draft" and first_s["unknown_count"] == 2
    assert second_s["status"] == "failed" and "declined" in second_s["error"]

    detail = owner.get(f"{base}/{first_s['id']}").json()["data"]
    assert {c["basis"] for c in detail["components"]} == {"observed", "unknown"}
    assert owner.post(f"{base}/{first_s['id']}/approve").status_code == 428
    approved = owner.post(f"{base}/{first_s['id']}/approve", headers={"If-Match": f'"{detail["version"]}"'}).json()[
        "data"
    ]
    assert approved["status"] == "approved"

    keep = approved["components"][0] | {"expected_behavior": "Starts card payment"}
    edited = owner.patch(
        f"{base}/{first_s['id']}",
        headers={"If-Match": f'"{approved["version"]}"'},
        json={"components": [keep, {"name": "Terms checkbox", "type": "checkbox", "basis": "observed"}]},
    ).json()["data"]
    assert edited["status"] == "draft", "editing an approved analysis needs review again"
    assert edited["components"][0]["id"] == keep["id"], "edited components keep their id"
    assert [c["name"] for c in edited["components"]] == ["Pay now", "Terms checkbox"]
    url = owner.get(f"{base}/{first_s['id']}/image-url").json()["data"]["url"]
    assert owner.client.get(url).content == PNG


# ---- Gap Analysis -------------------------------------------------------------------------------


def gap(sid: str, text: str, title: str, **kw: Any) -> dict[str, Any]:
    return {
        "category": "missing_ui_state",
        "module": "Booking",
        "feature": None,
        "title": title,
        "description": title,
        "impact": "Users get stuck",
        "suggestion": "Define it",
        "priority": "high",
        "confidence": "medium",
        "basis": "confirmed",
        "citations": cite(sid, text),
    } | kw


def test_gap_analysis_grounds_evidence_and_supports_review(
    owner: Api, project: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    booking = module(owner, pid, "Booking")
    approved_requirement(owner, pid, "A customer can choose a time slot", booking)
    assert owner.post(f"/api/v1/projects/{pid}/gap-analysis", json={}).json()["code"] == "ai_not_configured"

    def reply(request: LLMRequest) -> dict[str, Any]:
        sid, text = first(request, "requirement")
        return {
            "gaps": [
                gap(sid, text, "No behaviour defined when all time slots are unavailable"),
                gap(sid, text, "No behaviour defined when all time slots are unavailable"),  # repeat in one run
                gap(sid, "Slots are refunded automatically", "Invented rule"),  # quote not in any source
            ]
        }

    ai_runtime.set_llm_provider(ScriptedProvider([reply, reply]))
    run = owner.post(f"/api/v1/projects/{pid}/gap-analysis", json={"module_ids": [booking]}).json()["data"]
    run_pending(session_factory)
    summary = owner.get(f"/api/v1/jobs/{run['job']['id']}").json()["data"]["result"]
    assert (summary["created"], summary["merged_duplicates"], summary["discarded_unevidenced"]) == (1, 1, 1)
    g = owner.get(f"/api/v1/projects/{pid}/gaps").json()["data"][0]
    assert g["key"] == "GAP-001" and g["status"] == "open" and g["module_id"] == booking
    assert g["evidence"][0]["type"] == "requirement" and g["evidence"][0]["key"] == "REQ-001"

    owner.post(f"/api/v1/projects/{pid}/gap-analysis", json={})
    run_pending(session_factory)
    again = owner.get(f"/api/v1/projects/{pid}/gaps?q=unavailable").json()["data"]
    assert len(again) == 2 and again[0]["possible_duplicate_key"] == "GAP-001", "a later run flags repeats"

    url = f"/api/v1/projects/{pid}/gaps/{g['id']}"
    accepted = owner.patch(url, json={"status": "accepted"}, headers={"If-Match": '"1"'}).json()["data"]
    assert accepted["status"] == "accepted" and accepted["version"] == 2
    stale = owner.post(
        f"/api/v1/projects/{pid}/gaps/bulk-status",
        json={"items": [{"id": g["id"], "version": 1}], "status": "rejected"},
    ).json()["data"]
    assert stale["stale"] == [g["id"]]
    assert owner.get(f"/api/v1/projects/{pid}/gaps?status=accepted").json()["data"][0]["key"] == "GAP-001"


# ---- Test Case Generator ------------------------------------------------------------------------


def case(sid: str, text: str, title: str, **kw: Any) -> dict[str, Any]:
    return {
        "module": "Booking",
        "title": title,
        "expected_result": "Past dates should be unavailable.",
        "test_type": "negative",
        "priority": "high",
        "user_role": "customer",
        "preconditions": "",
        "steps": ["Open the date picker"],
        "confidence": "high",
        "citations": cite(sid, text),
    } | kw


def test_manual_test_cases_follow_the_format_and_versioning(owner: Api, project: dict[str, Any]) -> None:
    base = f"/api/v1/projects/{project['id']}/test-cases"
    bad = owner.post(base, json={"title": "Check the date picker", "expected_result": "Works"})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_title"
    tc = owner.post(
        base,
        json={
            "title": "Verify that a past date cannot be selected",
            "expected_result": "Past dates should be unavailable.",
        },
    ).json()["data"]
    assert tc["key"] == "TC_001" and tc["status"] == "draft"
    owner.post(f"{base}/{tc['id']}/approve", headers={"If-Match": '"1"'})
    edited = owner.patch(
        f"{base}/{tc['id']}", json={"expected_result": "Past dates are greyed out."}, headers={"If-Match": '"1"'}
    ).json()["data"]
    assert edited["current_version_no"] == 2 and edited["status"] == "draft" and edited["approved_version_no"] == 1
    assert (
        owner.patch(f"{base}/{tc['id']}", json={"title": "Bad title"}, headers={"If-Match": '"2"'}).status_code == 422
    )


def test_generation_keeps_grounded_well_formed_cases_only(
    owner: Api, project: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    booking = module(owner, pid, "Booking")
    owner.post(
        f"/api/v1/projects/{pid}/documents", files={"file": ("rules.md", b"Bookings close two hours before start.")}
    )
    run_pending(session_factory)
    ai_runtime.set_llm_provider(ScriptedProvider([]))
    job = owner.post(f"/api/v1/projects/{pid}/test-cases/generate", json={}).json()["data"]
    run_pending(session_factory)
    failed = owner.get(f"/api/v1/jobs/{job['id']}").json()["data"]
    assert failed["status"] == "failed" and "Approve some first" in failed["error"], "drafts are never a source"

    req = approved_requirement(owner, pid, "A customer cannot select a past date", booking)

    def reply(request: LLMRequest) -> dict[str, Any]:
        r_sid, r_text = first(request, "requirement")
        s_sid, s_text = first(request, "document")
        return {
            "test_cases": [
                case(r_sid, r_text, "Verify that a customer cannot select a past date"),
                case(r_sid, r_text, "Check that today is selectable"),  # wrong title format
                case(s_sid, s_text, "Verify that bookings close two hours before start"),  # only a document passage
                case(r_sid, "made-up quote that is not there", "Verify that something invented happens"),
                case(r_sid, r_text, "Verify that a customer can select tomorrow", test_type="positive"),
            ]
        }

    provider = ScriptedProvider([reply])
    ai_runtime.set_llm_provider(provider)
    job = owner.post(
        f"/api/v1/projects/{pid}/test-cases/generate",
        json={"max_count": 1, "test_types": ["negative"]},
        headers={"Idempotency-Key": "gen-1"},
    ).json()["data"]
    run_pending(session_factory)
    result = owner.get(f"/api/v1/jobs/{job['id']}").json()["data"]["result"]
    assert (
        result["created"],
        result["discarded_format"],
        result["discarded_unanchored"],
        result["discarded_uncited"],
    ) == (1, 1, 1, 1)
    assert 'max_cases="1"' in provider.requests[0].user
    cases = owner.get(f"/api/v1/projects/{pid}/test-cases?requirement_id={req['id']}").json()["data"]
    assert [c["current"]["title"] for c in cases] == ["Verify that a customer cannot select a past date"]
    assert cases[0]["current"]["source_refs"][0]["key"] == "REQ-001" and cases[0]["current"]["module_id"] == booking
    with session_factory() as db:
        assert db.execute(select(AIGeneration.task)).scalar_one() == "test_case_generation"


def test_export_xlsx_csv_pdf_in_the_default_format(owner: Api, project: dict[str, Any]) -> None:
    pid = project["id"]
    mod = module(owner, pid, "Coupon")
    base = f"/api/v1/projects/{pid}/test-cases"
    owner.post(
        base,
        json={
            "title": "Verify that an expired coupon cannot be applied",
            "module_id": mod,
            "expected_result": '=HYPERLINK("x") should never run',
        },
    )
    xlsx = owner.post(f"{base}/export", json={"format": "xlsx"})
    ws = load_workbook(io.BytesIO(xlsx.content)).active
    assert [c.value for c in ws[1]] == ["TC ID", "Module", "Title", "Expected Result"]
    assert [c.value for c in ws[2]][:3] == ["TC_001", "Coupon", "Verify that an expired coupon cannot be applied"]
    assert ws[2][3].value.startswith("'="), "spreadsheet formulas are neutralised"
    rows = list(
        csv.reader(
            io.StringIO(
                owner.post(f"{base}/export", json={"format": "csv", "columns": "extended"}).content.decode("utf-8-sig")
            )
        )
    )
    assert rows[0][-1] == "Sources" and rows[1][3].startswith("'=")
    pdf = owner.post(f"{base}/export", json={"format": "pdf"})
    assert pdf.content.startswith(b"%PDF") and pdf.headers["x-row-count"] == "1"


# ---- Bug Report Generator -----------------------------------------------------------------------


def bug_reply(sid: str | None = None, text: str = "", cause_quote: str | None = None) -> dict[str, Any]:
    return {
        "title": "Expired coupon is accepted at checkout",
        "description": "An expired coupon was applied.",
        "environment": "Chrome 131 on Windows 11",
        "preconditions": [{"text": "A coupon that expired yesterday", "basis": "reported"}],
        "steps": [{"text": "Apply the coupon at checkout", "basis": "reported"}],
        "expected_result": "The coupon is rejected with a message",
        "expected_citations": cite(sid, text) if sid else [],
        "actual_result": {"text": "The discount is applied", "basis": "reported"},
        "severity": "major",
        "priority": "P1",
        "suggested_root_cause": {
            "text": "Expiry is not checked",
            "citations": [{"source_id": sid or "S9", "quote": cause_quote or "nothing like this exists"}],
        },
        "related_module": "Coupon",
        "needs_confirmation": [],
    }


def test_bug_from_a_title_only_marks_everything_unconfirmed(
    owner: Api, project: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    ai_runtime.set_llm_provider(ScriptedProvider([bug_reply()]))
    res = owner.post(f"/api/v1/projects/{pid}/bugs/generate", data={"title": "Expired coupon accepted"}).json()["data"]
    assert res["bug"]["status"] == "generating" and res["bug"]["key"] == "BUG-001"
    run_pending(session_factory)
    bug = owner.get(f"/api/v1/projects/{pid}/bugs/{res['bug']['id']}").json()["data"]
    assert bug["status"] == "draft"
    assert all(s["basis"] == "inferred" for s in bug["steps"]), "no evidence given: steps cannot be 'reported'"
    assert {"steps", "environment", "expected_result"} <= set(bug["needs_confirmation"])
    assert bug["environment"] == "Needs confirmation" and bug["suggested_root_cause"] is None, "no evidence, no cause"
    final = owner.patch(
        f"/api/v1/projects/{pid}/bugs/{bug['id']}",
        json={"status": "final"},
        headers={"If-Match": f'"{bug["version"]}"'},
    )
    assert final.status_code == 409 and final.json()["code"] == "needs_confirmation"


def test_bug_with_evidence_cites_requirements_and_exports(
    owner: Api, project: dict[str, Any], session_factory: Any
) -> None:
    pid = project["id"]
    coupon = module(owner, pid, "Coupon")
    approved_requirement(owner, pid, "An expired coupon is rejected with a validation message", coupon)
    provider = ScriptedProvider(
        [lambda r: bug_reply(*first(r, "requirement"), cause_quote="An expired coupon is rejected")]
    )
    ai_runtime.set_llm_provider(provider)
    res = owner.post(
        f"/api/v1/projects/{pid}/bugs/generate",
        data={
            "title": "Expired coupon accepted",
            "module_id": coupon,
            "platform": "Web",
            "device": "Chrome 131",
            "actual": "Discount applied",
            "style": "bug_report",
        },
        files=[("files", ("shot.png", PNG)), ("files", ("rec.mp4", MP4))],
    ).json()["data"]
    run_pending(session_factory)
    assert len(provider.requests[0].images) == 1, "screenshots go to the model, recordings are evidence only"
    bug = owner.get(f"/api/v1/projects/{pid}/bugs/{res['bug']['id']}").json()["data"]
    assert bug["source_refs"][0]["key"] == "REQ-001" and "expected_result" not in bug["needs_confirmation"]
    assert bug["suggested_root_cause"] == "Expiry is not checked"
    assert [a["filename"] for a in bug["attachments"]] == ["shot.png", "rec.mp4"]
    md = owner.get(f"/api/v1/projects/{pid}/bugs/{bug['id']}/export").text
    assert md.startswith("**[BUG-001]") and "Severity: major | Priority: P1 | Module: Coupon" in md
    assert owner.get(f"/api/v1/projects/{pid}/bugs/{bug['id']}/export?style=professional").text.startswith("# BUG-001")
    done = owner.patch(
        f"/api/v1/projects/{pid}/bugs/{bug['id']}",
        json={"needs_confirmation": [], "status": "final"},
        headers={"If-Match": f'"{bug["version"]}"'},
    ).json()["data"]
    assert done["status"] == "final"


def test_bug_generation_failure_is_visible(owner: Api, project: dict[str, Any], session_factory: Any) -> None:
    ai_runtime.set_llm_provider(ScriptedProvider([LLMError("The model declined this content.", retryable=False)]))
    res = owner.post(f"/api/v1/projects/{project['id']}/bugs/generate", data={"title": "Crash on save"}).json()["data"]
    run_pending(session_factory)
    bug = owner.get(f"/api/v1/projects/{project['id']}/bugs/{res['bug']['id']}").json()["data"]
    assert bug["status"] == "failed" and "declined" in bug["error"]


def test_phase3_data_stays_inside_its_project(owner: Api, outsider: Api, session_factory: Any) -> None:
    mine = create_project(owner, "Mine")["id"]
    owner.post(
        f"/api/v1/projects/{mine}/test-cases",
        json={"title": "Verify that secrets stay private", "expected_result": "They do."},
    )
    theirs = create_project(outsider, "Theirs")["id"]
    assert outsider.get(f"/api/v1/projects/{theirs}/test-cases").json()["data"] == []
    assert outsider.get(f"/api/v1/projects/{mine}/test-cases").status_code == 404
