"""Import job posts and user-supplied history, and export statistics."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app import application_imports, scraper
from app.db import get_db
from app.deps import get_current_user
from app.models import User
from app.schemas import ApplicationImportCommitIn, ApplicationImportPreviewIn
from app.stats import compute_stats, stats_to_csv

router = APIRouter(prefix="/api", tags=["import"])


class ScrapeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


class DuplicateCheckRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    company: str = Field(default="", max_length=150)
    url: str = Field(default="", max_length=500)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A role title is required.")
        return value


@router.post("/jobs/scrape")
def scrape_job(
    payload: ScrapeRequest,
    user: User = Depends(get_current_user),
) -> dict:
    """Fetch and parse a job post. Never creates a job: the client shows the
    fields for review first, so a bad scrape cannot pollute the tracker.

    Failures return a reason the UI turns into a specific next step, because
    "could not import" alone leaves the user stuck.
    """
    try:
        job = scraper.scrape(payload.url)
    except scraper.ScrapeError as exc:
        raise HTTPException(
            status_code=exc.status,
            detail={"reason": exc.reason, "message": exc.message},
        )
    return job.as_dict()


@router.post("/jobs/import/check-duplicate")
def check_duplicate_job(
    payload: DuplicateCheckRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Find a possible existing card without creating or changing anything."""
    return {
        "match": application_imports.find_duplicate_job(
            db, user, payload.title, payload.company, payload.url
        )
    }


@router.post("/jobs/import/preview")
def preview_application_import(
    payload: ApplicationImportPreviewIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Parse user-supplied history without saving anything."""
    try:
        return application_imports.preview_application_import(
            db, user, payload.text, payload.source
        )
    except application_imports.ApplicationImportError as exc:
        raise HTTPException(
            status_code=422,
            detail={"reason": exc.reason, "message": exc.message},
        ) from exc


@router.post("/jobs/import")
def commit_application_import(
    payload: ApplicationImportCommitIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Reparse the reviewed text and create only selected, valid new rows."""
    try:
        return application_imports.commit_application_import(
            db,
            user,
            payload.text,
            payload.source,
            payload.selected_rows,
            payload.preview_hash,
        )
    except application_imports.ApplicationImportError as exc:
        raise HTTPException(
            status_code=422,
            detail={"reason": exc.reason, "message": exc.message},
        ) from exc


@router.get("/stats")
def get_stats(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict:
    return compute_stats(db, user)


@router.get("/stats/export.csv")
def export_stats_csv(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Response:
    stats = compute_stats(db, user)
    body = stats_to_csv(stats)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return Response(
        body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="trackajob-statistics-{stamp}.csv"'
        },
    )
