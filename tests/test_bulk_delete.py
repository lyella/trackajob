"""Atomic, owner-scoped bulk deletion for applications and resumes."""

import uuid

from sqlalchemy import text

from app.db import get_engine
from tests.conftest import signup

CONTENT = {
    "name": "Bulk Delete Tester",
    "email": "bulk@example.com",
    "links": [],
    "skills": [],
    "experience": [],
    "education": [],
    "projects": [],
}


def _make_job(client, title="Engineer"):
    response = client.post("/api/jobs", json={"title": title, "company": "Acme"})
    assert response.status_code == 201
    return response.json()["id"]


def _make_resume(client, name="Base resume"):
    response = client.post("/api/resumes", json={"name": name, "content": CONTENT})
    assert response.status_code == 201
    return response.json()["id"]


def _version_id(resume_id):
    with get_engine().connect() as conn:
        return conn.execute(
            text("SELECT id FROM resume_versions WHERE resume_id = :rid AND version = 1"),
            {"rid": resume_id},
        ).scalar_one()


def _linked_job(client, resume_id):
    job_id = _make_job(client)
    version_id = _version_id(resume_id)
    response = client.patch(
        f"/api/jobs/{job_id}", json={"resume_version_id": version_id}
    )
    assert response.status_code == 200
    return job_id, version_id


def test_bulk_delete_jobs_deletes_only_the_reviewed_ids(client, new_email):
    signup(client, new_email)
    ids = [_make_job(client, title=f"Job {index}") for index in range(3)]

    response = client.post("/api/jobs/bulk-delete", json={"ids": ids[:2]})

    assert response.status_code == 200, response.text
    assert response.json() == {"deleted_count": 2}
    remaining = client.get("/api/jobs").json()
    assert [job["id"] for job in remaining] == [ids[2]]
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 1


def test_bulk_delete_jobs_rejects_invalid_and_stale_batches_atomically(client, new_email):
    signup(client, new_email)
    job_id = _make_job(client)
    cases = [
        ({"ids": []}, 422),
        ({"ids": [job_id, job_id]}, 422),
        ({"ids": [0]}, 422),
        ({"ids": [job_id], "unexpected": True}, 422),
        ({"ids": [job_id, 999999]}, 404),
    ]

    for payload, expected_status in cases:
        response = client.post("/api/jobs/bulk-delete", json=payload)
        assert response.status_code == expected_status, response.text
        assert client.get(f"/api/jobs/{job_id}").status_code == 200


def test_bulk_delete_jobs_cannot_cross_accounts_or_run_logged_out(client, new_email):
    signup(client, new_email)
    owner_job = _make_job(client, title="Owner job")
    client.cookies.clear()
    signup(client, f"other-{uuid.uuid4().hex[:10]}@example.com")
    other_job = _make_job(client, title="Other job")

    response = client.post(
        "/api/jobs/bulk-delete", json={"ids": [other_job, owner_job]}
    )

    assert response.status_code == 404
    assert client.get(f"/api/jobs/{other_job}").status_code == 200
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM jobs")).scalar_one() == 2
    client.cookies.clear()
    assert client.post("/api/jobs/bulk-delete", json={"ids": [other_job]}).status_code == 401


def test_bulk_delete_resumes_removes_versions_and_unlinks_only_affected_jobs(client, new_email):
    signup(client, new_email)
    first = _make_resume(client, "First")
    second = _make_resume(client, "Second")
    keep = _make_resume(client, "Keep")
    response = client.post(
        f"/api/resumes/{first}/versions",
        json=dict(CONTENT, summary="Second version"),
    )
    assert response.status_code == 201
    first_job, _ = _linked_job(client, first)
    second_job, _ = _linked_job(client, second)
    kept_job, kept_version = _linked_job(client, keep)

    response = client.post(
        "/api/resumes/bulk-delete", json={"ids": [first, second]}
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"deleted_count": 2}
    assert [resume["id"] for resume in client.get("/api/resumes").json()] == [keep]
    for job_id in (first_job, second_job):
        job = client.get(f"/api/jobs/{job_id}").json()
        assert job["resume_version_id"] is None
        assert job["sent_resume"] is None
    kept = client.get(f"/api/jobs/{kept_job}").json()
    assert kept["resume_version_id"] == kept_version
    with get_engine().connect() as conn:
        versions = conn.execute(
            text("SELECT resume_id, count(*) FROM resume_versions GROUP BY resume_id")
        ).all()
        assert versions == [(keep, 1)]


def test_bulk_delete_resumes_rejects_stale_batches_without_detaching_links(client, new_email):
    signup(client, new_email)
    resume_id = _make_resume(client)
    job_id, version_id = _linked_job(client, resume_id)
    cases = [
        ({"ids": []}, 422),
        ({"ids": [resume_id, resume_id]}, 422),
        ({"ids": [-1]}, 422),
        ({"ids": [resume_id, 999999]}, 404),
    ]

    for payload, expected_status in cases:
        response = client.post("/api/resumes/bulk-delete", json=payload)
        assert response.status_code == expected_status, response.text
        assert client.get(f"/api/resumes/{resume_id}").status_code == 200
        assert client.get(f"/api/jobs/{job_id}").json()["resume_version_id"] == version_id


def test_bulk_delete_resumes_cannot_cross_accounts_or_run_logged_out(client, new_email):
    signup(client, new_email)
    owner_resume = _make_resume(client, "Owner resume")
    client.cookies.clear()
    signup(client, f"other-{uuid.uuid4().hex[:10]}@example.com")
    other_resume = _make_resume(client, "Other resume")

    response = client.post(
        "/api/resumes/bulk-delete", json={"ids": [other_resume, owner_resume]}
    )

    assert response.status_code == 404
    assert client.get(f"/api/resumes/{other_resume}").status_code == 200
    with get_engine().connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM resumes")).scalar_one() == 2
        assert conn.execute(text("SELECT count(*) FROM resume_versions")).scalar_one() == 2
    client.cookies.clear()
    assert (
        client.post("/api/resumes/bulk-delete", json={"ids": [other_resume]}).status_code
        == 401
    )
