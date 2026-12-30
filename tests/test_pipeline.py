"""Follow-ups, cover letters, per-version stats, and the inbound email sync."""

import json
from datetime import timedelta

from app.config import get_settings
from app.models import utcnow
from tests.conftest import signup


def _make_job(client, **overrides):
    payload = {
        "title": "Backend Engineer",
        "company": "Acme",
        "description": "Build APIs.",
        "status": "applied",
    }
    payload.update(overrides)
    r = client.post("/api/jobs", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def _make_resume(client, name="Base resume"):
    content = {
        "name": "Test User",
        "summary": "Engineer.",
        "skills": ["Python"],
        "experience": [],
        "education": [],
        "projects": [],
    }
    r = client.post("/api/resumes", json={"name": name, "content": content})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_cover_letter_roundtrip(client, new_email):
    signup(client, new_email)
    job = _make_job(client, cover_letter="Dear Acme, ...")
    assert job["cover_letter"] == "Dear Acme, ..."
    r = client.patch(f"/api/jobs/{job['id']}", json={"cover_letter": "Dear Acme, updated."})
    assert r.status_code == 200
    assert r.json()["cover_letter"] == "Dear Acme, updated."


def test_follow_up_due_only_when_active_and_stale(client, new_email):
    signup(client, new_email)
    old = (utcnow() - timedelta(days=10)).isoformat()
    recent = utcnow().isoformat()

    stale = _make_job(client, status="applied")
    r = client.patch(f"/api/jobs/{stale['id']}", json={"last_contact_at": old})
    assert r.json()["follow_up_due"] is True
    assert r.json()["days_since_contact"] >= 10

    fresh = _make_job(client, status="applied")
    r = client.patch(f"/api/jobs/{fresh['id']}", json={"last_contact_at": recent})
    assert r.json()["follow_up_due"] is False

    # Rejected applications never need a follow-up, however old.
    rejected = _make_job(client, status="rejected")
    r = client.patch(f"/api/jobs/{rejected['id']}", json={"last_contact_at": old})
    assert r.json()["follow_up_due"] is False
    assert r.json()["days_since_contact"] is None

    # Clearing the contact date falls back to the status history (just now).
    r = client.patch(f"/api/jobs/{stale['id']}", json={"last_contact_at": None})
    assert r.json()["last_contact_at"] is None
    assert r.json()["follow_up_due"] is False


def test_snooze_roundtrip_suppresses_stats_without_rewriting_history(client, new_email):
    signup(client, new_email)
    old = (utcnow() - timedelta(days=10)).isoformat()
    job = _make_job(client, status="applied")
    responded = client.patch(
        f"/api/jobs/{job['id']}", json={"last_contact_at": old}
    )
    before = responded.json()
    assert before["follow_up_due"] is True
    assert before["snoozed_until"] is None

    tomorrow = (utcnow() + timedelta(days=1)).date().isoformat()
    today = utcnow().date().isoformat()
    snoozed = client.patch(
        f"/api/jobs/{job['id']}", json={"snoozed_until": tomorrow}
    )
    assert snoozed.status_code == 200, snoozed.text
    assert snoozed.json()["snoozed_until"] == tomorrow
    assert snoozed.json()["follow_up_due"] is True, "raw recency is preserved"
    assert snoozed.json()["status_history"] == before["status_history"]
    assert client.get("/api/stats").json()["totals"]["followups_due"] == 0

    # The selected date itself is eligible again; only later dates suppress it.
    eligible = client.patch(
        f"/api/jobs/{job['id']}", json={"snoozed_until": today}
    )
    assert eligible.status_code == 200
    assert client.get("/api/stats").json()["totals"]["followups_due"] == 1

    cleared = client.patch(f"/api/jobs/{job['id']}", json={"snoozed_until": None})
    assert cleared.status_code == 200
    assert cleared.json()["snoozed_until"] is None
    assert client.get("/api/stats").json()["totals"]["followups_due"] == 1

    invalid = client.patch(
        f"/api/jobs/{job['id']}", json={"snoozed_until": "not-a-date"}
    )
    assert invalid.status_code == 422


def test_stats_by_resume_version(client, new_email):
    signup(client, new_email)
    rid = _make_resume(client)
    latest = next(r["latest_version"] for r in client.get("/api/resumes").json() if r["id"] == rid)

    # Linkage uses the ResumeVersion row id, which the API does not expose
    # directly; read it from the test database.
    from app.db import get_session_factory
    from app.models import ResumeVersion
    from sqlalchemy import select

    db = get_session_factory()()
    version_id = db.execute(
        select(ResumeVersion.id).where(ResumeVersion.resume_id == rid)
    ).scalars().first()
    db.close()

    job = _make_job(client, status="applied")
    r = client.patch(f"/api/jobs/{job['id']}", json={"resume_version_id": version_id})
    assert r.status_code == 200
    assert r.json()["sent_resume"] == f"Base resume v{latest}"

    stats = client.get("/api/stats").json()
    by_version = stats["by_resume_version"]
    assert len(by_version) == 1
    assert by_version[0]["version"] == f"Base resume v{latest}"
    assert by_version[0]["tracked"] == 1
    assert by_version[0]["applied"] == 1
    assert stats["totals"]["with_resume"] == 1


def test_inbound_mail_updates_matched_job(client, new_email, monkeypatch):
    monkeypatch.setenv("INBOUND_MAIL_SECRET", "sekret")
    get_settings.cache_clear()
    try:
        signup(client, new_email)
        me = client.get("/api/auth/me").json()
        assert me["inbound_address"].startswith("jobs+")
        to = me["inbound_address"]

        job = _make_job(client, status="applied", company="Acme")

        # No secret -> 404 (endpoint disabled/unauthenticated).
        r = client.post("/api/inbound/mail", json={"to": to, "subject": "x", "text": "y"})
        assert r.status_code == 404

        headers = {"X-Inbound-Secret": "sekret"}
        r = client.post(
            "/api/inbound/mail",
            json={
                "to": to,
                "from": "recruiter@acme.com",
                "subject": "Acme — interview invitation",
                "text": "We'd like to schedule an interview for the Backend Engineer role at Acme.",
            },
            headers=headers,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["matched"] is True and body["job_id"] == job["id"]
        assert body["status"] == "interview" and body["changed"] is True

        after = client.get(f"/api/jobs/{job['id']}").json()
        assert after["status"] == "interview"
        assert after["last_contact_at"] is not None
        assert "interview invitation" in after["notes"]
        assert after["follow_up_due"] is False  # just contacted

        # An old "application received" receipt must not downgrade the interview.
        r = client.post(
            "/api/inbound/mail",
            json={
                "to": to,
                "from": "recruiter@acme.com",
                "subject": "Acme: application received",
                "text": "Thank you for applying to Acme.",
            },
            headers=headers,
        )
        assert r.json()["changed"] is False
        assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "interview"

        # Unknown sender content matches nothing and changes nothing.
        r = client.post(
            "/api/inbound/mail",
            json={"to": to, "subject": "Newsletter", "text": "weekly jobs digest"},
            headers=headers,
        )
        assert r.json()["matched"] is False
    finally:
        get_settings.cache_clear()


def test_inbound_mail_unknown_token(client, monkeypatch):
    monkeypatch.setenv("INBOUND_MAIL_SECRET", "sekret")
    get_settings.cache_clear()
    try:
        r = client.post(
            "/api/inbound/mail",
            json={"to": "jobs+0000000000000000@example.com", "subject": "hi", "text": "hi"},
            headers={"X-Inbound-Secret": "sekret"},
        )
        assert r.status_code == 404
    finally:
        get_settings.cache_clear()
