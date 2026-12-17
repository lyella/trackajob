"""Download endpoints for the latest resume version, both formats."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.exporters import docx_bytes, jpg_bytes, pdf_bytes, pdf_page_count, png_bytes
from app.models import Resume, ResumeVersion, User
from app.schemas import ResumeContent

router = APIRouter(prefix="/api/resumes", tags=["export"])

_DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _content(
    db: Session, user: User, resume_id: int, version: int | None = None
) -> tuple[str, ResumeContent]:
    """Latest snapshot by default; a specific version when asked, so the
    version history can re-download exactly what was sent to an employer."""
    resume = db.get(Resume, resume_id)
    if resume is None or resume.user_id != user.id:
        raise HTTPException(status_code=404, detail="resume not found")
    query = select(ResumeVersion).where(ResumeVersion.resume_id == resume_id)
    if version is not None:
        query = query.where(ResumeVersion.version == version)
    row = db.execute(query.order_by(ResumeVersion.version.desc())).scalars().first()
    if row is None:
        raise HTTPException(status_code=404, detail="version not found")
    return resume.name, ResumeContent.model_validate_json(row.content)


def _disposition(name: str, ext: str, inline: bool = False) -> str:
    safe = "".join(ch if ch.isalnum() or ch in " .-" else "_" for ch in name) or "resume"
    # attachment (default) forces a download; inline lets the in-app preview
    # render the same URL in an <iframe> (PDF) or <img> (PNG/JPG).
    kind = "inline" if inline else "attachment"
    return f"{kind}; filename=\"{safe.strip()}.{ext}\""


@router.get("/{resume_id}/export/pdf")
def export_pdf(
    resume_id: int,
    version: int | None = None,
    inline: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    name, content = _content(db, user, resume_id, version)
    return Response(
        pdf_bytes(content),
        media_type="application/pdf",
        headers={"Content-Disposition": _disposition(name, "pdf", inline)},
    )


@router.get("/{resume_id}/export/docx")
def export_docx(
    resume_id: int,
    version: int | None = None,
    inline: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    name, content = _content(db, user, resume_id, version)
    return Response(
        docx_bytes(content),
        media_type=_DOCX_TYPE,
        headers={"Content-Disposition": _disposition(name, "docx", inline)},
    )


@router.get("/{resume_id}/export/png")
def export_png(
    resume_id: int,
    version: int | None = None,
    dpi: int = 150,
    page: int = 1,
    inline: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """First page of the styled PDF as PNG — the image export, and the same
    bytes the in-app preview shows."""
    name, content = _content(db, user, resume_id, version)
    dpi = min(max(dpi, 72), 300)
    return Response(
        png_bytes(content, dpi, page),
        media_type="image/png",
        headers={"Content-Disposition": _disposition(name, "png", inline)},
    )


@router.get("/{resume_id}/export/jpg")
def export_jpg(
    resume_id: int,
    version: int | None = None,
    dpi: int = 150,
    page: int = 1,
    inline: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    name, content = _content(db, user, resume_id, version)
    dpi = min(max(dpi, 72), 300)
    return Response(
        jpg_bytes(content, dpi, page),
        media_type="image/jpeg",
        headers={"Content-Disposition": _disposition(name, "jpg", inline)},
    )


@router.get("/{resume_id}/export/pages")
def export_pages(
    resume_id: int,
    version: int | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Page count of the styled PDF export — the in-app PDF preview renders each
    page as an image, so it works even in browsers that cannot show a PDF in
    an iframe."""
    _, content = _content(db, user, resume_id, version)
    return {"pages": pdf_page_count(content)}
