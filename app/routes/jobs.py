"""Job tracker: CRUD over saved job posts with a status workflow. Every
status change appends to the history; the plan asks for timestamps on
status changes, and the JSON history doubles as a change log for the UI."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import JobPost, Resume, ResumeVersion, User, utcnow
from app.schemas import (
    BulkDeleteIn,
    BulkDeleteOut,
    JobCreate,
    JobOut,
    JobStatusEntry,
    JobUpdate,
)
from app.stats import follow_up_status

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _parse_iso(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=422, detail="last_contact_at must be an ISO timestamp")
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _applied_on(history: list[JobStatusEntry]) -> str | None:
    """Return the first applied calendar date without timezone day shifts."""
    for entry in history:
        if entry.status != "applied":
            continue
        try:
            value = datetime.fromisoformat(entry.at.replace("Z", "+00:00"))
        except ValueError:
            continue
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value.date().isoformat()
    return None


def _job_out(
    db: Session, job: JobPost, resume_names: dict[int, str] | None = None
) -> JobOut:
    sent_resume = None
    if job.resume_version_id:
        if resume_names is not None:
            sent_resume = resume_names.get(job.resume_version_id)
        else:
            version = db.get(ResumeVersion, job.resume_version_id)
            if version is not None:
                resume = db.get(Resume, version.resume_id)
                if resume is not None:
                    sent_resume = f"{resume.name} v{version.version}"
    history = [JobStatusEntry(**e) for e in json.loads(job.status_history)]
    due, days = follow_up_status(job)
    return JobOut(
        id=job.id,
        title=job.title,
        company=job.company,
        source=job.source,
        url=job.url,
        description=job.description,
        status=job.status,
        notes=job.notes,
        status_history=history,
        resume_version_id=job.resume_version_id,
        sent_resume=sent_resume,
        cover_letter=job.cover_letter or "",
        last_contact_at=job.last_contact_at.isoformat() if job.last_contact_at else None,
        snoozed_until=job.snoozed_until.isoformat() if job.snoozed_until else None,
        follow_up_due=due,
        days_since_contact=days,
        applied_on=_applied_on(history),
        created_at=job.created_at.isoformat(),
        updated_at=job.updated_at.isoformat(),
    )


def _owned_job(db: Session, user: User, job_id: int) -> JobPost:
    job = db.get(JobPost, job_id)
    if job is None or job.user_id != user.id:
        raise HTTPException(status_code=404, detail="job not found")
    return job


@router.post("", status_code=201)
def create_job(
    payload: JobCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobOut:
    job = JobPost(
        user_id=user.id,
        title=payload.title,
        company=payload.company,
        source=payload.source,
        url=payload.url,
        description=payload.description,
        notes=payload.notes,
        cover_letter=payload.cover_letter,
        status=payload.status,
        status_history=json.dumps([{"status": payload.status, "at": utcnow().isoformat()}]),
    )
    db.add(job)
    db.commit()
    return _job_out(db, job)


def _resume_names_by_version(
    db: Session, user: User, jobs: list[JobPost]
) -> dict[int, str]:
    """Fetch every list label in one query instead of two lookups per job."""
    version_ids = {job.resume_version_id for job in jobs if job.resume_version_id is not None}
    if not version_ids:
        return {}
    rows = db.execute(
        select(ResumeVersion.id, ResumeVersion.version, Resume.name)
        .join(Resume, ResumeVersion.resume_id == Resume.id)
        .where(
            Resume.user_id == user.id,
            ResumeVersion.id.in_(version_ids),
        )
    ).all()
    return {
        version_id: f"{name} v{version}"
        for version_id, version, name in rows
    }


@router.get("")
def list_jobs(
    status: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[JobOut]:
    query = select(JobPost).where(JobPost.user_id == user.id).order_by(
        JobPost.updated_at.desc()
    )
    if status is not None:
        query = query.where(JobPost.status == status)
    jobs = list(db.execute(query).scalars())
    resume_names = _resume_names_by_version(db, user, jobs)
    return [_job_out(db, job, resume_names) for job in jobs]


@router.get("/{job_id}")
def get_job(
    job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> JobOut:
    return _job_out(db, _owned_job(db, user, job_id))


@router.patch("/{job_id}")
def update_job(
    job_id: int,
    payload: JobUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> JobOut:
    job = _owned_job(db, user, job_id)
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] and data["status"] != job.status:
        history = json.loads(job.status_history)
        history.append({"status": data["status"], "at": utcnow().isoformat()})
        job.status_history = json.dumps(history)
        job.status = data["status"]
    if "notes" in data and data["notes"] is not None:
        job.notes = data["notes"]
    if "cover_letter" in data and data["cover_letter"] is not None:
        job.cover_letter = data["cover_letter"]
    if "last_contact_at" in data:
        job.last_contact_at = _parse_iso(data["last_contact_at"]) if data["last_contact_at"] else None
    if "snoozed_until" in data:
        # Do not append status history here: history is the fallback contact
        # timestamp, so a snooze must not postpone follow-up beyond its date.
        job.snoozed_until = data["snoozed_until"]
    if "resume_version_id" in data:
        version_id = data["resume_version_id"]
        if version_id is None:
            job.resume_version_id = None
        else:
            version = db.get(ResumeVersion, version_id)
            resume = db.get(Resume, version.resume_id) if version else None
            if version is None or resume is None or resume.user_id != user.id:
                raise HTTPException(status_code=422, detail="unknown resume version for this account")
            job.resume_version_id = version_id
    for field in ("title", "company", "source", "url", "description"):
        if field in data and data[field] is not None:
            setattr(job, field, data[field])
    # updated_at is maintained by the model; the status history is the only
    # place the UI can read a real "last touched" time from, so an edit that
    # is not a status change still records a timestamped entry.
    if any(
        k in data
        for k in ("title", "company", "source", "url", "description", "notes", "cover_letter", "last_contact_at")
    ):
        history = json.loads(job.status_history)
        history.append({"status": job.status, "at": utcnow().isoformat()})
        job.status_history = json.dumps(history)
    db.commit()
    return _job_out(db, job)


@router.post("/bulk-delete")
def bulk_delete_jobs(
    payload: BulkDeleteIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BulkDeleteOut:
    """Delete a reviewed batch atomically, without crossing account boundaries."""
    jobs = list(
        db.execute(
            select(JobPost).where(
                JobPost.user_id == user.id,
                JobPost.id.in_(payload.ids),
            )
        ).scalars()
    )
    if len(jobs) != len(payload.ids):
        raise HTTPException(
            status_code=404,
            detail=(
                "One or more applications could not be found. "
                "Refresh and try again; nothing was deleted."
            ),
        )
    db.execute(
        delete(JobPost).where(
            JobPost.user_id == user.id,
            JobPost.id.in_(payload.ids),
        )
    )
    db.commit()
    return BulkDeleteOut(deleted_count=len(jobs))


@router.delete("/{job_id}", status_code=204)
def delete_job(
    job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> None:
    job = _owned_job(db, user, job_id)
    db.delete(job)
    db.commit()
