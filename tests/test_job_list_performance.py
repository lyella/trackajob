"""Query-count regression for application lists with linked resume versions."""

from sqlalchemy import event, text

from app.db import get_engine
from tests.conftest import signup

CONTENT = {
    "name": "List Performance",
    "links": [],
    "skills": [],
    "experience": [],
    "education": [],
    "projects": [],
}


def _linked_job(client, index):
    resume = client.post(
        "/api/resumes",
        json={"name": f"Resume {index}", "content": CONTENT},
    )
    assert resume.status_code == 201
    resume_id = resume.json()["id"]
    job = client.post("/api/jobs", json={"title": f"Job {index}"})
    assert job.status_code == 201
    job_id = job.json()["id"]
    with get_engine().connect() as conn:
        version_id = conn.execute(
            text("SELECT id FROM resume_versions WHERE resume_id = :rid"),
            {"rid": resume_id},
        ).scalar_one()
    linked = client.patch(
        f"/api/jobs/{job_id}", json={"resume_version_id": version_id}
    )
    assert linked.status_code == 200


def _list_with_select_count(client):
    statements = []

    def record_select(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", record_select)
    try:
        response = client.get("/api/jobs")
    finally:
        event.remove(engine, "before_cursor_execute", record_select)
    assert response.status_code == 200
    return len(statements), response.json()


def test_application_list_does_not_lookup_each_linked_resume(client, new_email):
    signup(client, new_email)
    _linked_job(client, 1)
    single_count, single_body = _list_with_select_count(client)
    assert single_body[0]["sent_resume"] == "Resume 1 v1"

    for index in range(2, 6):
        _linked_job(client, index)
    multiple_count, multiple_body = _list_with_select_count(client)

    assert len(multiple_body) == 5
    assert {job["title"]: job["sent_resume"] for job in multiple_body} == {
        f"Job {index}": f"Resume {index} v1" for index in range(1, 6)
    }
    assert multiple_count == single_count, (
        "SELECT count grew with linked resumes; list serialization is performing N+1 lookups: "
        f"1 job={single_count}, 5 jobs={multiple_count}"
    )
