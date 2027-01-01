import secrets
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class KnownDevice(Base):
    """A device + country pair that has already passed login verification.

    Stored so a familiar browser in a familiar country signs in without a
    code. The fingerprint is a hash of coarse browser signals, never a full
    user agent: it only needs to be stable enough to recognise the same
    browser, and storing less is better.
    """

    __tablename__ = "known_devices"
    __table_args__ = (UniqueConstraint("user_id", "fingerprint", "country"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    country: Mapped[str] = mapped_column(String(8), default="")
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LoginChallenge(Base):
    """A pending login that needs a 6-digit code, plus the code itself.

    Only a hash of the code is stored, so a database leak does not hand out
    working login codes. The challenge row is the short-lived proof that the
    password was already correct, which is why it is separate from a session:
    no session exists until the code is verified.
    """

    __tablename__ = "login_challenges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    challenge: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    country: Mapped[str] = mapped_column(String(8), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RateLimitHit(Base):
    """One row per counted attempt, used to throttle auth endpoints.

    Counted in the database rather than in memory because Vercel functions
    are stateless: an in-process counter resets on every cold start and is
    not shared between instances, so it would not actually throttle anyone.

    Rows age out and are pruned opportunistically, so the table stays small
    without needing a scheduled job.
    """

    __tablename__ = "rate_limit_hits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # "<bucket>:<subject>", e.g. "login:203.0.113.5" or "forgot:user@example.com"
    key: Mapped[str] = mapped_column(String(255), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True, default=utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    # Email verification. Existing accounts are treated as verified by the
    # migration in db.ensure_schema_upgrades, so nobody is locked out.
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Personal inbound address token (jobs+<token>@domain) for the recruiter-email
    # sync: a mail provider webhook posts to /api/inbound/mail and the token in
    # the recipient address identifies the account. Random per user, not a
    # secret on its own — the webhook secret guards the endpoint.
    inbound_token: Mapped[str] = mapped_column(
        String(32), unique=True, default=lambda: secrets.token_hex(8)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuthToken(Base):
    """Single-use, expiring tokens for email verification and password reset.

    Only the SHA-256 hash of the token is stored. A database leak therefore
    does not hand an attacker working reset links. The raw token exists only
    in the email we send.
    """

    __tablename__ = "auth_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    # "verify" or "reset"
    purpose: Mapped[str] = mapped_column(String(16), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    # Set when consumed. A used token can never be replayed.
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SessionToken(Base):
    __tablename__ = "sessions"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime]


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ResumeVersion(Base):
    __tablename__ = "resume_versions"
    __table_args__ = (UniqueConstraint("resume_id", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resume_id: Mapped[int] = mapped_column(ForeignKey("resumes.id"), index=True)
    # Full-document version number within the resume, 1, 2, 3...
    version: Mapped[int] = mapped_column(Integer)
    # Complete resume JSON snapshot. Diff and revert in M6 compare snapshots;
    # storing sections as rows would make both harder for no benefit at this
    # scale. See ADR-0007.
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class JobPost(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    company: Mapped[str] = mapped_column(String(150), default="")
    source: Mapped[str] = mapped_column(String(80), default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    # The pasted job description text; manual paste is the only ingestion
    # path in v1 (ADR-0002).
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="interested")
    notes: Mapped[str] = mapped_column(Text, default="")
    # JSON array of {"status": str, "at": iso} entries, appended on change.
    status_history: Mapped[str] = mapped_column(Text, default="[]")
    # Which resume version was sent for this application (M6 linkage).
    resume_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Cover letter text sent with this application, so "what did I send" is
    # answered for letters as well as the resume.
    cover_letter: Mapped[str] = mapped_column(Text, default="")
    # Last time the user heard from / contacted the recruiter. Drives the
    # follow-up nudge: active applications with no contact for 7+ days.
    last_contact_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Date-only snooze for Next Actions and follow-up nudges. The card becomes
    # eligible again on this date; null means no snooze.
    snoozed_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class TailorUsage(Base):
    """One row per tailoring call: metering set from M1's measured costs."""

    __tablename__ = "tailor_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    # Integer micro-dollars keep the column exact and portable.
    cost_micro_usd: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
