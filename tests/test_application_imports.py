"""Batch imports use only user-supplied text and always require review."""

import uuid

import pytest
from sqlalchemy import event

from app.application_imports import (
    MAX_IMPORT_CHARS,
    ApplicationImportError,
    parse_application_import,
)
from app.db import get_engine
from app.models import utcnow
from tests.conftest import signup


LINKEDIN_CSV = """Company,Title,Applied Date,URL
Acme,Backend Developer,2026-01-15,https://www.linkedin.com/jobs/view/123?utm_source=email#details
Beta,Platform Engineer,15 Jan 2026,https://www.linkedin.com/jobs/view/456
"""


def _preview(client, payload):
    response = client.post("/api/jobs/import/preview", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _commit(client, payload, selected_rows, preview=None):
    reviewed = preview or _preview(client, payload)
    return client.post(
        "/api/jobs/import",
        json={
            **payload,
            "selected_rows": selected_rows,
            "preview_hash": reviewed["preview_hash"],
        },
    )


def _check_duplicate(client, payload):
    response = client.post("/api/jobs/import/check-duplicate", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["match"]


def test_import_endpoints_require_auth(client):
    payload = {"text": LINKEDIN_CSV, "source": "LinkedIn"}
    assert client.post("/api/jobs/import/preview", json=payload).status_code == 401
    assert (
        client.post(
            "/api/jobs/import",
            json={**payload, "selected_rows": [2], "preview_hash": "0" * 64},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/jobs/import/check-duplicate", json={"title": "Engineer"}
        ).status_code
        == 401
    )


def test_preview_then_commit_only_selected_rows(client, new_email):
    signup(client, new_email)
    payload = {"text": LINKEDIN_CSV, "source": ""}
    body = _preview(client, payload)

    assert len(body["preview_hash"]) == 64
    assert body["row_count"] == 2
    assert body["importable_count"] == 2
    assert body["invalid_count"] == 0
    assert body["rows"][0]["source"] == "LinkedIn"
    assert body["rows"][0]["applied_on"] == "2026-01-15"
    assert body["rows"][1]["applied_on"] == "2026-01-15"
    assert body["rows"][0]["url"] == "https://www.linkedin.com/jobs/view/123?utm_source=email"
    assert client.get("/api/jobs").json() == [], "preview must never save applications"

    commit = _commit(client, payload, [2], body)
    assert commit.status_code == 200
    assert commit.json()["created_count"] == 1
    assert commit.json()["skipped_count"] == 0

    jobs = client.get("/api/jobs").json()
    assert len(jobs) == 1
    job = jobs[0]
    assert job["title"] == "Backend Developer"
    assert job["company"] == "Acme"
    assert job["source"] == "LinkedIn"
    assert job["status"] == "applied"
    assert job["applied_on"] == "2026-01-15"
    assert job["status_history"] == [{"status": "applied", "at": "2026-01-15"}]
    assert job["created_at"] != "2026-01-15T00:00:00", "import time is not backdated"


def test_large_commit_preserves_rows_and_batches_returning_inserts(client, new_email):
    signup(client, new_email)
    row_count = 142
    text = "Title,Company,URL,Applied Date\n" + "\n".join(
        f"Engineer {index},Acme,https://example.com/jobs/{index},2026-01-01"
        for index in range(row_count)
    )
    payload = {"text": text, "source": ""}
    preview = _preview(client, payload)
    selected = [row["row"] for row in preview["rows"]]

    engine = get_engine()
    insert_count = 0

    def count_insert(conn, cursor, statement, parameters, context, executemany):
        nonlocal insert_count
        if statement.lstrip().upper().startswith("INSERT") and "INTO jobs" in statement:
            insert_count += 1

    event.listen(engine, "before_cursor_execute", count_insert)
    try:
        result = _commit(client, payload, selected, preview)
    finally:
        event.remove(engine, "before_cursor_execute", count_insert)

    assert result.status_code == 200
    body = result.json()
    assert body["created_count"] == row_count
    assert len(body["created_ids"]) == row_count
    assert len(set(body["created_ids"])) == row_count
    if getattr(engine.dialect, "insert_returning", False) or getattr(
        engine.dialect, "supports_returning", False
    ):
        # 142 rows at 50 per batch means three round trips, not 142.
        assert insert_count <= 3
    assert len(client.get("/api/jobs").json()) == row_count


def test_commit_rejects_text_that_does_not_match_the_preview(client, new_email):
    signup(client, new_email)
    payload = {"text": LINKEDIN_CSV, "source": ""}
    reviewed = _preview(client, payload)
    changed = {**payload, "text": LINKEDIN_CSV.replace("Acme", "Changed")}

    response = client.post(
        "/api/jobs/import",
        json={
            **changed,
            "selected_rows": [2],
            "preview_hash": reviewed["preview_hash"],
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"]["reason"] == "stale-preview"
    assert client.get("/api/jobs").json() == []


def test_selected_rows_must_be_positive_and_unique(client, new_email):
    signup(client, new_email)
    payload = {"text": LINKEDIN_CSV, "source": ""}
    reviewed = _preview(client, payload)
    for rows in ([2, 2], [0], [-1]):
        response = client.post(
            "/api/jobs/import",
            json={**payload, "selected_rows": rows, "preview_hash": reviewed["preview_hash"]},
        )
        assert response.status_code == 422
    assert client.get("/api/jobs").json() == []


def test_existing_and_in_file_duplicates_are_skipped(client, new_email):
    signup(client, new_email)
    payload = {"text": LINKEDIN_CSV, "source": "LinkedIn"}
    first = _commit(client, payload, [2])
    assert first.status_code == 200

    before = client.get("/api/jobs").json()
    preview = _preview(client, payload)
    assert client.get("/api/jobs").json() == before, "preview leaves existing jobs untouched"
    assert preview["rows"][0]["duplicate"].startswith("Already tracked")
    assert preview["rows"][0]["duplicate_kind"] == "existing"
    assert preview["duplicate_count"] == 1

    repeated = _commit(client, payload, [2, 3], preview)
    assert repeated.status_code == 200
    assert repeated.json()["created_count"] == 1, "only the new URL is imported"
    assert repeated.json()["skipped_count"] == 1
    assert len(client.get("/api/jobs").json()) == 2

    duplicate_text = """Title,Company,URL,Applied Date
One,Acme,https://example.com/job?utm_source=a,2026-01-01
Two,Acme,https://example.com/job?utm_source=b,2026-01-02
"""
    duplicate_payload = {"text": duplicate_text, "source": ""}
    duplicate_preview = _preview(client, duplicate_payload)
    assert duplicate_preview["rows"][1]["duplicate"] == "Duplicate of row 2 in this import."
    assert duplicate_preview["rows"][1]["duplicate_kind"] == "input"
    assert duplicate_preview["rows"][1]["duplicate_of"] == 2
    result = _commit(client, duplicate_payload, [2, 3], duplicate_preview)
    assert result.status_code == 200
    assert result.json()["created_count"] == 1
    assert result.json()["skipped_count"] == 1


def test_one_alternate_in_file_duplicate_can_be_selected(client, new_email):
    signup(client, new_email)
    payload = {
        "text": """Title,Company,URL,Applied Date
One,Acme,https://example.com/alternate,2026-01-01
Two,Acme,https://example.com/alternate?utm_source=copy,2026-01-02
""",
        "source": "",
    }
    preview = _preview(client, payload)
    result = _commit(client, payload, [3], preview)
    assert result.status_code == 200
    assert result.json()["created_count"] == 1
    jobs = client.get("/api/jobs").json()
    assert [job["title"] for job in jobs] == ["Two"]


def test_duplicate_checks_are_scoped_to_the_current_user(client, new_email):
    signup(client, new_email)
    payload = {"text": LINKEDIN_CSV, "source": "LinkedIn"}
    assert _commit(client, payload, [2]).status_code == 200

    client.cookies.clear()
    signup(client, f"other-{uuid.uuid4().hex[:10]}@example.com")
    preview = _preview(client, payload)
    assert preview["rows"][0]["duplicate"] == ""
    assert preview["duplicate_count"] == 0
    assert _commit(client, payload, [2], preview).json()["created_count"] == 1
    assert len(client.get("/api/jobs").json()) == 1


def test_single_capture_duplicate_check_uses_shared_identity_rules(client, new_email):
    signup(client, new_email)
    blank = client.post("/api/jobs/import/check-duplicate", json={"title": "   "})
    assert blank.status_code == 422
    created = client.post(
        "/api/jobs",
        json={
            "title": "Engineer",
            "company": "Acme",
            "url": "https://ph.indeed.com/viewjob?jk=abc123&hl=en",
            "status": "applied",
        },
    )
    job_id = created.json()["id"]

    exact = _check_duplicate(
        client,
        {
            "title": "Engineer",
            "company": "Acme",
            "url": "https://ph.indeed.com/viewjob?from=post_apply&tk=one&jk=abc123&hl=en",
        },
    )
    assert exact["id"] == job_id
    assert exact["kind"] == "url"
    assert exact["status"] == "applied"

    possible = _check_duplicate(
        client,
        {
            "title": "Engineer",
            "company": "Acme",
            "url": "https://ph.indeed.com/viewjob?jk=different",
        },
    )
    assert possible["id"] == job_id
    assert possible["kind"] == "possible"

    missing_url = _check_duplicate(
        client, {"title": "  engineer  ", "company": "acme", "url": ""}
    )
    assert missing_url["id"] == job_id
    assert missing_url["kind"] == "identity"

    assert (
        _check_duplicate(
            client,
            {
                "title": "Designer",
                "company": "Beta",
                "url": "https://example.com/other",
            },
        )
        is None
    )
    assert [job["id"] for job in client.get("/api/jobs").json()] == [job_id]


def test_single_capture_duplicate_check_is_user_scoped(client, new_email):
    signup(client, new_email)
    client.post(
        "/api/jobs",
        json={
            "title": "Engineer",
            "company": "Acme",
            "url": "https://example.com/job",
        },
    )
    client.cookies.clear()
    signup(client, f"other-{uuid.uuid4().hex[:10]}@example.com")

    assert (
        _check_duplicate(
            client,
            {
                "title": "Engineer",
                "company": "Acme",
                "url": "https://example.com/job",
            },
        )
        is None
    )


def test_single_capture_duplicate_check_prefers_exact_url(client, new_email):
    signup(client, new_email)
    exact = client.post(
        "/api/jobs",
        json={
            "title": "Engineer",
            "company": "Acme",
            "url": "https://example.com/jobs/one",
        },
    ).json()
    client.post(
        "/api/jobs",
        json={
            "title": "Engineer",
            "company": "Acme",
            "url": "https://example.com/jobs/two",
        },
    )

    match = _check_duplicate(
        client,
        {
            "title": "Engineer",
            "company": "Acme",
            "url": "http://EXAMPLE.com:80/jobs/one?utm_source=email",
        },
    )
    assert match["id"] == exact["id"]
    assert match["kind"] == "url"


def test_invalid_rows_are_visible_and_never_saved(client, new_email):
    signup(client, new_email)
    text = """Title,Company,URL,Applied Date
,Acme,https://example.com/1,2026-01-01
Engineer,Acme,javascript:alert(1),2026-01-01
Engineer,Acme,https://example.com/2,01/02/2026
Engineer,,,2026-01-01
"""
    payload = {"text": text, "source": "Indeed"}
    body = _preview(client, payload)
    assert body["invalid_count"] == 4
    assert body["importable_count"] == 0
    assert "Role title" in body["rows"][0]["errors"][0]
    assert any("http" in error for error in body["rows"][1]["errors"])
    assert any("ambiguous" in error for error in body["rows"][2]["errors"])
    assert any("Company" in error for error in body["rows"][3]["errors"])

    commit = _commit(client, payload, [2, 3, 4, 5, 999], body)
    assert commit.status_code == 200
    assert commit.json()["created_count"] == 0
    assert commit.json()["skipped_count"] == 5
    assert client.get("/api/jobs").json() == []


def test_invalid_url_hosts_and_schemes_are_rejected():
    urls = (
        "https://exa mple.com/job",
        "https://user@example.com/job",
        "https://example.com:bad/job",
        "ftp://example.com/job",
        "https:///missing-host",
        "https://exa_mple.com/job",
    )
    for index, url in enumerate(urls):
        row = parse_application_import(
            f"Engineer | Acme | {url} | 2026-01-01 | Indeed", "Indeed"
        )[0]
        assert row.errors, f"{url} should be rejected"
        assert row.url == ""


def test_url_canonicalization_dedupes_equivalents_without_collapsing_distinct_jobs(
    client, new_email
):
    signup(client, new_email)
    created = client.post(
        "/api/jobs",
        json={
            "title": "Engineer",
            "company": "Acme",
            "url": "http://EXAMPLE.com:80/jobs/one;session=abc?ref=keep&utm_source=x",
            "status": "applied",
        },
    )
    assert created.status_code == 201
    payload = {
        "text": """Title,Company,URL,Applied Date
Engineer,Acme,https://example.com/jobs/one;session=abc?ref=keep&utm_medium=y,2026-01-01
Engineer,Acme,https://example.com/jobs/one;session=def?ref=keep,2026-01-01
Engineer,Acme,https://example.com/jobs/one;session=def?ref=other,2026-01-01
""",
        "source": "",
    }
    preview = _preview(client, payload)
    assert preview["rows"][0]["duplicate_kind"] == "existing"
    assert preview["rows"][1]["duplicate"] == "", "path params can identify distinct jobs"
    assert preview["rows"][2]["duplicate"] == "", "generic ref keys are not discarded"
    result = _commit(client, payload, [3], preview)
    assert result.json()["created_count"] == 1


def test_indeed_tracking_params_dedupe_without_collapsing_vacancy_keys(client, new_email):
    signup(client, new_email)
    created = client.post(
        "/api/jobs",
        json={
            "title": "Engineer",
            "company": "Acme",
            "url": "https://ph.indeed.com/viewjob?jk=abc123&hl=en",
            "status": "applied",
        },
    )
    assert created.status_code == 201
    payload = {
        "text": """Title,Company,URL,Applied Date
Engineer,Acme,https://ph.indeed.com/viewjob?from=app-tracker-post_apply-appcard&tk=one&jk=abc123&hl=en,2026-01-01
Engineer,Acme,https://ph.indeed.com/viewjob?jk=abc123&hl=en&tk=two,2026-01-01
Engineer,Acme,https://ph.indeed.com/viewjob?jk=different&from=post_apply&tk=one,2026-01-01
Engineer,Acme,https://ph.indeed.com/viewjob?jk=abc123&hl=en&ref=other,2026-01-01
""",
        "source": "",
    }

    preview = _preview(client, payload)
    assert preview["rows"][0]["duplicate_kind"] == "existing"
    assert preview["rows"][1]["duplicate_kind"] == "existing"
    assert preview["rows"][2]["duplicate"] == "", "jk identifies the vacancy"
    assert preview["rows"][3]["duplicate"] == "", "generic ref keys are preserved"
    result = _commit(client, payload, [4, 5], preview)
    assert result.json()["created_count"] == 2


def test_indeed_tracking_cleanup_does_not_apply_to_other_hosts(client, new_email):
    signup(client, new_email)
    created = client.post(
        "/api/jobs",
        json={
            "title": "Engineer",
            "company": "Acme",
            "url": "https://example.com/job?from=one&tk=one",
        },
    )
    assert created.status_code == 201
    payload = {
        "text": """Title,Company,URL,Applied Date
Engineer,Acme,https://example.com/job?from=two&tk=two,2026-01-01
""",
        "source": "",
    }

    preview = _preview(client, payload)
    assert preview["rows"][0]["duplicate"] == ""


def test_pipe_import_and_missing_date_use_import_date(client, new_email):
    signup(client, new_email)
    before = utcnow().date().isoformat()
    text = """# title | company | url | date | source
Platform Engineer | Acme | https://www.indeed.com/viewjob?jk=abc | 15 January 2026 |
Designer | Beta | | | Indeed
"""
    payload = {"text": text, "source": ""}
    preview = _preview(client, payload)
    assert preview["importable_count"] == 2
    assert preview["rows"][0]["row"] == 2
    assert preview["rows"][0]["source"] == "Indeed"
    assert preview["rows"][0]["applied_on"] == "2026-01-15"
    assert preview["rows"][1]["applied_on"] == ""
    assert "import date" in preview["rows"][1]["warnings"][0]

    result = _commit(client, payload, [2, 3], preview)
    after = utcnow().date().isoformat()
    assert result.status_code == 200
    assert result.json()["created_count"] == 2
    jobs = client.get("/api/jobs").json()
    assert {job["title"] for job in jobs} == {"Platform Engineer", "Designer"}
    designer = next(job for job in jobs if job["title"] == "Designer")
    assert designer["applied_on"] in {before, after}
    assert designer["source"] == "Indeed"


def test_pipe_rows_with_commas_and_multiline_csv_keep_their_identity(client, new_email):
    signup(client, new_email)
    pipe = _preview(
        client,
        {
            "text": "Backend Developer | Acme, Inc | https://example.com/pipe | 2026-01-15 | LinkedIn",
            "source": "",
        },
    )
    assert pipe["importable_count"] == 1
    assert pipe["rows"][0]["company"] == "Acme, Inc"

    commented = _preview(
        client,
        {
            "text": "# exported from LinkedIn, 2026\nBackend Developer | Acme, Inc | https://example.com/pipe | 2026-01-15 | LinkedIn",
            "source": "",
        },
    )
    assert commented["importable_count"] == 1

    pipe_in_csv_header = _preview(
        client,
        {"text": '"Title","Company|Name"\nEngineer,Acme\n', "source": ""},
    )
    assert pipe_in_csv_header["importable_count"] == 1
    assert pipe_in_csv_header["rows"][0]["company"] == "Acme"

    multiline = _preview(
        client,
        {
            "text": '''Title,Company,Description,URL,Applied Date
Engineer,Acme,"line one
line two",https://example.com/1,2026-01-01
Next,Beta,,https://example.com/2,2026-01-02
''',
            "source": "",
        },
    )
    assert [row["row"] for row in multiline["rows"]] == [2, 4]

    single_column = _preview(client, {"text": "Title\nEngineer\n", "source": ""})
    assert single_column["row_count"] == 1
    assert single_column["rows"][0]["title"] == "Engineer"
    assert single_column["invalid_count"] == 1


def test_datetime_dates_keep_the_supplied_calendar_day(client, new_email):
    signup(client, new_email)
    payload = {
        "text": """Title,Company,URL,Applied Date
One,Acme,https://example.com/1,2026-01-15T23:30:00-05:00
Two,Beta,https://example.com/2,2026-01-15 23:30 UTC
""",
        "source": "",
    }
    preview = _preview(client, payload)
    assert [row["applied_on"] for row in preview["rows"]] == ["2026-01-15", "2026-01-15"]
    result = _commit(client, payload, [2, 3], preview)
    assert result.json()["created_count"] == 2
    jobs = client.get("/api/jobs").json()
    assert {job["applied_on"] for job in jobs} == {"2026-01-15"}
    assert {job["status_history"][0]["at"] for job in jobs} == {"2026-01-15"}


def test_numeric_date_edges_are_never_guessed():
    for raw in ("13/01/2026", "01/13/2026"):
        row = parse_application_import(
            f"Engineer | Acme | https://example.com/job | {raw} |", ""
        )[0]
        assert row.applied_on == "2026-01-13"
        assert not row.errors
    for raw in ("12/11/2026", "01/02/26", "2026-02-30"):
        row = parse_application_import(
            f"Engineer | Acme | https://example.com/job | {raw} |", ""
        )[0]
        assert row.errors


def test_spreadsheet_datetime_formats_and_excel_year_pivot():
    for raw, expected in (
        ("12/25/26, 9:54 AM", "2026-12-25"),
        ("25/12/26, 9:54 AM", "2026-12-25"),
        ("12/25/2026, 9:54 AM", "2026-12-25"),
        ("01/13/29, 9:54 AM", "2029-01-13"),
        ("01/13/30, 9:54 AM", "1930-01-13"),
        ("12/25/26 9:54:05 PM", "2026-12-25"),
    ):
        row = parse_application_import(
            f"Engineer | Acme | https://example.com/job | {raw} |", ""
        )[0]
        assert row.applied_on == expected, (raw, row.errors)
        assert not row.errors


def test_spreadsheet_datetime_rejects_ambiguity_and_invalid_times():
    for raw, message in (
        ("01/02/26, 9:54 AM", "ambiguous"),
        ("12/25/26, 13:54 AM", "invalid time"),
        ("12/25/26, 9:99 AM", "invalid time"),
    ):
        row = parse_application_import(
            f"Engineer | Acme | https://example.com/job | {raw} |", ""
        )[0]
        assert row.applied_on == ""
        assert any(message in error for error in row.errors)


def test_two_digit_year_date_only_has_actionable_error():
    spreadsheet = parse_application_import(
        "Engineer | Acme | https://example.com/job | 12/25/26 |", ""
    )[0]
    assert spreadsheet.applied_on == ""
    assert any("four-digit year" in error for error in spreadsheet.errors)

    ambiguous = parse_application_import(
        "Engineer | Acme | https://example.com/job | 01/02/26 |", ""
    )[0]
    assert ambiguous.applied_on == ""
    assert any("ambiguous" in error for error in ambiguous.errors)
    assert any("four-digit year" in error for error in ambiguous.errors)


def test_spreadsheet_datetime_csv_import_roundtrip(client, new_email):
    signup(client, new_email)
    payload = {
        "text": """Title,Company,URL,Applied Date
Engineer,Acme,https://example.com/job,"12/25/26, 9:54 AM"
""",
        "source": "",
    }
    preview = _preview(client, payload)
    assert preview["rows"][0]["applied_on"] == "2026-12-25"
    assert preview["rows"][0]["errors"] == []

    result = _commit(client, payload, [2], preview)
    assert result.json()["created_count"] == 1
    job = client.get("/api/jobs").json()[0]
    assert job["applied_on"] == "2026-12-25"
    assert job["status_history"] == [{"status": "applied", "at": "2026-12-25"}]


def test_same_title_and_company_with_new_url_is_only_a_warning(client, new_email):
    signup(client, new_email)
    created = client.post(
        "/api/jobs",
        json={
            "title": "Engineer",
            "company": "Acme",
            "url": "https://example.com/jobs/one",
            "status": "applied",
        },
    )
    assert created.status_code == 201
    payload = {
        "text": "Title,Company,URL,Applied Date\nEngineer,Acme,https://example.com/jobs/two,2026-01-01\n",
        "source": "",
    }
    preview = _preview(client, payload)
    row = preview["rows"][0]
    assert row["duplicate"] == ""
    assert "Possible duplicate" in row["warnings"][0]
    result = _commit(client, payload, [2], preview)
    assert result.json()["created_count"] == 1


def test_identity_duplicate_rule_is_symmetric_in_both_row_orders(client, new_email):
    signup(client, new_email)
    no_url_first = {
        "text": """Engineer | Acme | | 2026-01-01 |
Engineer | Acme | https://example.com/engineer | 2026-01-02 |
""",
        "source": "",
    }
    preview = _preview(client, no_url_first)
    assert preview["rows"][1]["duplicate_kind"] == "input"
    result = _commit(client, no_url_first, [1, 2], preview)
    assert result.json()["created_count"] == 1
    assert result.json()["skipped_count"] == 1

    url_first = {
        "text": """Designer | Beta | https://example.com/designer | 2026-01-01 |
Designer | Beta | | 2026-01-02 |
""",
        "source": "",
    }
    preview = _preview(client, url_first)
    assert preview["rows"][1]["duplicate_kind"] == "input"
    result = _commit(client, url_first, [1, 2], preview)
    assert result.json()["created_count"] == 1
    assert result.json()["skipped_count"] == 1
    assert len(client.get("/api/jobs").json()) == 2

    # The same either-side-lacks-URL rule applies against existing jobs.
    client.post(
        "/api/jobs",
        json={"title": "Manager", "company": "Acme", "status": "applied"},
    )
    existing_without_url = _preview(
        client,
        {"text": "Manager | Acme | https://example.com/manager | 2026-01-01 |", "source": ""},
    )
    assert existing_without_url["rows"][0]["duplicate_kind"] == "existing"

    client.post(
        "/api/jobs",
        json={
            "title": "Director",
            "company": "Beta",
            "url": "https://example.com/director",
            "status": "applied",
        },
    )
    existing_with_url = _preview(
        client,
        {"text": "Director | Beta | | 2026-01-01 |", "source": ""},
    )
    assert existing_with_url["rows"][0]["duplicate_kind"] == "existing"


def test_invalid_unicode_is_a_clean_client_error(client, new_email):
    signup(client, new_email)
    response = client.post(
        "/api/jobs/import/preview",
        content=b'{"text":"Title\\n\\ud800","source":""}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["reason"] == "invalid-unicode"


def test_import_limits_and_unknown_columns_fail_cleanly(client, new_email):
    signup(client, new_email)
    missing_header = client.post(
        "/api/jobs/import/preview", json={"text": "a,b\n1,2\n", "source": ""}
    )
    assert missing_header.status_code == 422
    assert missing_header.json()["detail"]["reason"] == "missing-header"

    too_many = "\n".join(f"Role {i} | Acme | | 2026-01-01 | Indeed" for i in range(1001))
    with pytest.raises(ApplicationImportError) as caught:
        parse_application_import(too_many, "Indeed")
    assert caught.value.reason == "too-many-rows"

    with pytest.raises(ApplicationImportError) as caught:
        parse_application_import("x" * (MAX_IMPORT_CHARS + 1), "Indeed")
    assert caught.value.reason == "too-large"

    extra = client.post(
        "/api/jobs/import/preview",
        json={"text": LINKEDIN_CSV, "source": "", "unexpected": True},
    )
    assert extra.status_code == 422
