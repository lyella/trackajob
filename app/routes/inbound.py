"""Inbound recruiter email: a webhook that turns received mail into tracker
updates.

No OAuth: the user forwards recruiter mail (or points their mail provider's
inbound route) to their personal address jobs+<token>@<inbound domain>.
The provider POSTs the message to /api/inbound/mail with the shared secret
in the X-Inbound-Secret header; the token in the recipient address identifies
the account, and the message body decides the status change.

Matching is deliberately conservative: the company or job title must appear in
the subject/body, and the status only ever moves forward along the funnel
(interested -> applied -> interview -> offer, or -> rejected). Anything
unrecognised is appended to the matched job's notes as "email logged", never
guessed at.
"""

import json
import re

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import JobPost, User, utcnow

router = APIRouter(prefix="/api/inbound", tags=["inbound"])

# Funnel rank: a status never moves backwards from an email.
_RANK = {"interested": 0, "applied": 1, "interview": 2, "offer": 3, "rejected": -1, "closed": -1}

_INTENTS = [
    ("offer", re.compile(r"\boffer\b|\bwe'd like to extend|extend an offer", re.I)),
    ("interview", re.compile(r"\binterview\b|\bschedule a call\b|phone screen", re.I)),
    ("rejected", re.compile(r"regret|not moving forward|unfortunately|we (?:will not|won't) be|position has been (?:filled|closed)", re.I)),
    ("applied", re.compile(r"application (?:was |has been )?received|thank you for (?:your|applying)|we received your application", re.I)),
]


class InboundMail(BaseModel):
    to: str = Field(min_length=3, max_length=320)
    from_: str = Field(default="", max_length=320, alias="from")
    subject: str = Field(default="", max_length=500)
    text: str = Field(default="", max_length=100000)

    model_config = {"populate_by_name": True}


def _token_from_address(to: str) -> str | None:
    match = re.match(r"\s*jobs\+([0-9a-f]{16})@", to, re.I)
    return match.group(1).lower() if match else None


def _detect_status(subject: str, text: str) -> str | None:
    blob = f"{subject}\n{text}"
    for status, pattern in _INTENTS:
        if pattern.search(blob):
            return status
    return None


def _match_job(db: Session, user: User, subject: str, text: str) -> JobPost | None:
    """Best-scoring job whose company or title appears in the message."""
    blob = f"{subject}\n{text}".lower()
    jobs = list(db.execute(select(JobPost).where(JobPost.user_id == user.id)).scalars())
    best, best_score = None, 0
    for job in jobs:
        score = 0
        company = (job.company or "").strip().lower()
        title = (job.title or "").strip().lower()
        if len(company) >= 3 and company in blob:
            score += 2
        if len(title) >= 5 and title in blob:
            score += 3
        # Prefer active applications when scores tie.
        if score and job.status in ("applied", "interview", "offer"):
            score += 1
        if score > best_score:
            best, best_score = job, score
    return best


@router.post("/mail")
def inbound_mail(
    payload: InboundMail,
    x_inbound_secret: str = Header(default=""),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    if not settings.inbound_mail_secret or x_inbound_secret != settings.inbound_mail_secret:
        raise HTTPException(status_code=404, detail="not found")
    token = _token_from_address(payload.to)
    user = None
    if token:
        user = db.execute(select(User).where(User.inbound_token == token)).scalars().first()
    if user is None:
        raise HTTPException(status_code=404, detail="unknown inbound address")

    subject = payload.subject or "(no subject)"
    text = payload.text or ""
    job = _match_job(db, user, subject, text)
    if job is None:
        return {"ok": True, "matched": False}

    status = _detect_status(subject, text)
    now = utcnow()
    note_line = f"[email {now.isoformat()[:10]}] From {payload.from_ or 'unknown'}: {subject}"
    job.notes = (job.notes + "\n" + note_line).strip() if job.notes else note_line
    job.last_contact_at = now

    changed = False
    if status and status != job.status:
        # Never downgrade from a better stage (e.g. an old "applied" receipt
        # arriving after the interview invite).
        if _RANK.get(status, 0) > _RANK.get(job.status, 0) or status == "rejected":
            history = json.loads(job.status_history or "[]")
            history.append({"status": status, "at": now.isoformat()})
            job.status_history = json.dumps(history)
            job.status = status
            changed = True
    db.commit()
    return {"ok": True, "matched": True, "job_id": job.id, "status": job.status, "changed": changed}
