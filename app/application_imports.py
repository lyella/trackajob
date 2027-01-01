"""Review and import user-supplied application history.

This module never contacts a job board. The user supplies CSV/TSV text or
pipe-separated rows, previews the parsed result, then selects the rows to
import. The commit path parses the original text again rather than trusting
normalized rows sent back by the browser.

Duplicates are detected by normalized job URL, falling back to normalized
title + company when no URL exists. Same title + company with different URLs
is only a warning: those can be genuinely different vacancies.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import ipaddress
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.models import JobPost, User, utcnow

MAX_IMPORT_CHARS = 1_000_000
MAX_IMPORT_ROWS = 1_000
# Keep each multi-row INSERT below older SQLite parameter limits while still
# avoiding one network round trip per imported application.
_IMPORT_INSERT_BATCH_SIZE = 50

_FIELD_LIMITS = {
    "title": 200,
    "company": 150,
    "source": 80,
    "url": 500,
    "description": 50_000,
    "notes": 10_000,
}


class ApplicationImportError(Exception):
    """A client-safe import failure with a machine-readable reason."""

    def __init__(self, message: str, reason: str):
        super().__init__(message)
        self.message = message
        self.reason = reason


@dataclass
class ImportRow:
    row: int
    title: str = ""
    company: str = ""
    source: str = ""
    url: str = ""
    description: str = ""
    notes: str = ""
    applied_on: str = ""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    duplicate: str = ""
    duplicate_kind: str = ""
    duplicate_of: int | None = None
    url_key: str = field(default="", repr=False)
    identity_key: str = field(default="", repr=False)

    def as_dict(self) -> dict:
        return {
            "row": self.row,
            "title": self.title,
            "company": self.company,
            "source": self.source,
            "url": self.url,
            "description": self.description,
            "notes": self.notes,
            "applied_on": self.applied_on,
            "errors": self.errors,
            "warnings": self.warnings,
            "duplicate": self.duplicate,
            "duplicate_kind": self.duplicate_kind,
            "duplicate_of": self.duplicate_of,
        }


def _header(value: str) -> str:
    value = (value or "").lstrip("\ufeff").strip().casefold()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


_HEADER_ALIASES = {
    "title": "title",
    "job title": "title",
    "position": "title",
    "role": "title",
    "job": "title",
    "company": "company",
    "company name": "company",
    "employer": "company",
    "organization": "company",
    "organisation": "company",
    "url": "url",
    "job url": "url",
    "job posting url": "url",
    "link": "url",
    "job link": "url",
    "linkedin url": "url",
    "indeed url": "url",
    "applied date": "applied_on",
    "application date": "applied_on",
    "date applied": "applied_on",
    "applied at": "applied_on",
    "date": "applied_on",
    "source": "source",
    "board": "source",
    "site": "source",
    "platform": "source",
    "description": "description",
    "job description": "description",
    "details": "description",
    "notes": "notes",
    "note": "notes",
    "comments": "notes",
}
_TITLE_HEADERS = {"title", "job title", "position", "role", "job"}
_PIPE_FIELDS = ("title", "company", "url", "applied_on", "source", "description", "notes")
# Keep generic keys such as ``ref``: on some career sites they identify the
# vacancy rather than track the visit. Only remove unambiguous tracking keys.
_TRACKING_KEYS = {"trk", "trkinfo", "trackingid", "lipi", "licu", "epsp"}
# Indeed uses these for visit attribution. Its ``jk`` parameter identifies the
# vacancy and must remain, as must generic keys such as ``ref`` on every host.
_INDEED_TRACKING_KEYS = {"from", "tk"}


def _is_indeed_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    return (
        host == "indeed.com"
        or host.endswith(".indeed.com")
        or host == "indeed.com.ph"
        or host.endswith(".indeed.com.ph")
    )


def _single_line(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _utf8(value: str) -> bytes:
    try:
        return value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ApplicationImportError(
            "Import data contains invalid Unicode. Save or export it as UTF-8 and try again.",
            "invalid-unicode",
        ) from exc


def _identity_key(title: str, company: str) -> str:
    def normalize(value: str) -> str:
        return re.sub(r"[^\w]+", " ", value.casefold(), flags=re.UNICODE).strip()

    return f"{normalize(title)}|{normalize(company)}"


def _normalize_url(raw: str) -> str:
    value = _single_line(raw)
    if not value:
        return ""
    if re.search(r"[\x00-\x20\x7f]", value):
        raise ValueError("URL must not contain spaces or control characters.")
    if not re.match(r"^[a-z][a-z0-9+.-]*:", value, re.I):
        value = "https://" + value
    try:
        parsed = urlparse(value)
        hostname = parsed.hostname
    except ValueError as exc:
        raise ValueError("URL is not valid.") from exc
    if parsed.scheme.lower() not in ("http", "https") or not hostname:
        raise ValueError("URL must be a valid http:// or https:// link.")
    if parsed.username or parsed.password:
        raise ValueError("URL must not contain a username or password.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("URL has an invalid port.") from exc

    raw_host = hostname.lower().rstrip(".")
    try:
        host = ipaddress.ip_address(raw_host).compressed
    except ValueError:
        try:
            host = raw_host.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise ValueError("URL has an invalid host.") from exc
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if len(host) > 253 or not re.fullmatch(rf"{label}(?:\.{label})*", host):
            raise ValueError("URL has an invalid host.")
    if ":" in host:
        host = f"[{host}]"
    default_port = (parsed.scheme.lower() == "http" and port == 80) or (
        parsed.scheme.lower() == "https" and port == 443
    )
    netloc = host if port is None or default_port else f"{host}:{port}"
    return urlunparse(
        (
            parsed.scheme.lower(),
            netloc,
            parsed.path or "/",
            parsed.params,
            parsed.query,
            "",
        )
    )


def _url_key(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(_normalize_url(url))
    except ValueError:
        return url.strip()
    tracking_keys = _TRACKING_KEYS | (
        _INDEED_TRACKING_KEYS if _is_indeed_host(parsed.hostname or "") else set()
    )
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_") and key.casefold() not in tracking_keys
    ]
    path = parsed.path.rstrip("/") or "/"
    # Job postings do not change identity merely because a visitor used http
    # instead of https. Path parameters stay in the key: they can identify a
    # session or vacancy and must not be collapsed away.
    scheme = "https" if parsed.scheme.lower() in ("http", "https") else parsed.scheme.lower()
    return urlunparse(
        (
            scheme,
            parsed.netloc.lower(),
            path,
            parsed.params,
            urlencode(sorted(query)),
            "",
        )
    )


def _infer_source(url: str) -> str:
    host = (urlparse(url).hostname or "").lower() if url else ""
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        return "LinkedIn"
    if _is_indeed_host(host):
        return "Indeed"
    return ""


def _parse_spreadsheet_datetime(value: str) -> str | None:
    """Parse numeric spreadsheet date-times without guessing day/month order.

    Two-digit years follow Excel's default 2029 pivot: 00-29 means 2000-2029
    and 30-99 means 1930-1999. The time is validated but the supplied calendar
    day is preserved for the date-only application history.
    """
    match = re.fullmatch(
        r"(\d{1,2})([/-])(\d{1,2})\2(\d{4}|\d{2})(?:\s*,\s*|\s+)"
        r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)",
        value,
        flags=re.I,
    )
    if not match:
        return None
    first, _, second, year_text, hour, minute, seconds, period = match.groups()
    a, b = int(first), int(second)
    if a > 12 and b <= 12:
        day, month = a, b
    elif b > 12 and a <= 12:
        month, day = a, b
    else:
        raise ValueError(
            f"Date '{value}' is ambiguous. Use YYYY-MM-DD or spell out the month."
        )

    time_value = f"{hour}:{minute}{f':{seconds}' if seconds else ''} {period.upper()}"
    time_format = "%I:%M:%S %p" if seconds else "%I:%M %p"
    try:
        datetime.strptime(time_value, time_format)
    except ValueError as exc:
        raise ValueError(
            f"Date '{value}' has an invalid time. Use h:mm AM/PM."
        ) from exc

    year = int(year_text)
    if len(year_text) == 2:
        year += 2000 if year <= 29 else 1900
    try:
        return date(year, month, day).isoformat()
    except ValueError as exc:
        raise ValueError(f"Date '{value}' is not valid.") from exc


def _parse_applied_on(raw: str) -> str:
    value = _single_line(raw)
    if not value:
        return ""
    # ISO dates and datetimes are unambiguous. For a datetime, preserve the
    # calendar date as supplied rather than shifting it through a timezone.
    iso_candidate = value.replace("Z", "+00:00")
    iso_candidate = re.sub(r"\s+UTC$", "+00:00", iso_candidate, flags=re.I)
    try:
        return datetime.fromisoformat(iso_candidate).date().isoformat()
    except ValueError:
        pass

    for fmt in (
        "%Y/%m/%d",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d %Y",
        "%B %d %Y",
        "%d %b, %Y",
        "%d %B, %Y",
    ):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue

    spreadsheet_datetime = _parse_spreadsheet_datetime(value)
    if spreadsheet_datetime is not None:
        return spreadsheet_datetime

    numeric = re.fullmatch(r"(\d{1,2})([/-])(\d{1,2})\2(\d{4})", value)
    if numeric:
        first, _, second, year = numeric.groups()
        a, b = int(first), int(second)
        if a > 12 and b <= 12:
            day, month = a, b
        elif b > 12 and a <= 12:
            month, day = a, b
        else:
            raise ValueError(
                f"Date '{value}' is ambiguous. Use YYYY-MM-DD or spell out the month."
            )
        try:
            return date(int(year), month, day).isoformat()
        except ValueError as exc:
            raise ValueError(f"Date '{value}' is not valid.") from exc
    short_year = re.fullmatch(
        r"(\d{1,2})([/-])(\d{1,2})\2(\d{2})(?:\s*,?\s+.*)?", value
    )
    if short_year:
        first, _, second, _ = short_year.groups()
        if int(first) <= 12 and int(second) <= 12:
            raise ValueError(
                f"Date '{value}' is ambiguous and uses a two-digit year. "
                "Use YYYY-MM-DD with a four-digit year or spell out the month."
            )
        raise ValueError(
            f"Date '{value}' uses a two-digit year. "
            "Use YYYY-MM-DD with a four-digit year."
        )
    raise ValueError(f"Date '{value}' is not recognized. Use YYYY-MM-DD.")


def _make_row(row_number: int, values: dict[str, str], default_source: str) -> ImportRow:
    row = ImportRow(row=row_number)
    row.title = _single_line(values.get("title", ""))
    row.company = _single_line(values.get("company", ""))
    row.source = _single_line(values.get("source", ""))
    row.description = (values.get("description", "") or "").strip()
    row.notes = (values.get("notes", "") or "").strip()

    raw_url = _single_line(values.get("url", ""))
    try:
        row.url = _normalize_url(raw_url)
    except ValueError as exc:
        row.errors.append(str(exc))

    raw_date = _single_line(values.get("applied_on", ""))
    try:
        row.applied_on = _parse_applied_on(raw_date)
    except ValueError as exc:
        row.errors.append(str(exc))
    if not raw_date:
        row.warnings.append("No application date supplied; the import date will be used.")

    row.source = row.source or _single_line(default_source) or _infer_source(row.url)
    if not row.title:
        row.errors.append("Role title is required.")
    if not row.company and not row.url:
        row.errors.append("Company is required when the job URL is blank.")
    for field_name, limit in _FIELD_LIMITS.items():
        value = getattr(row, field_name)
        if len(value) > limit:
            row.errors.append(f"{field_name.replace('_', ' ').title()} exceeds {limit} characters.")

    row.url_key = _url_key(row.url) if row.url and not row.errors else ""
    row.identity_key = _identity_key(row.title, row.company) if row.title else ""
    return row


def _parse_csv(text: str, default_source: str) -> list[ImportRow]:
    sample = text[:8192]
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",\t;").delimiter
    except csv.Error:
        first_line = next((line for line in text.splitlines() if line.strip()), "")
        delimiter = "\t" if "\t" in first_line else ";" if ";" in first_line else ","

    reader = csv.reader(io.StringIO(text), delimiter=delimiter, strict=True)
    records: list[tuple[int, list[str]]] = []
    previous_end = 0
    try:
        for values in reader:
            # csv.line_num is the record's END line. Keep its start so a
            # quoted multiline description does not shift every later label.
            records.append((previous_end + 1, values))
            previous_end = reader.line_num
    except csv.Error as exc:
        raise ApplicationImportError(
            f"Could not parse the CSV: {exc}. Check quotes and delimiters, then try again.",
            "invalid-csv",
        ) from exc

    header_index = None
    columns: dict[str, int] = {}
    for index, (_, values) in enumerate(records[:25]):
        headers = [_header(value) for value in values]
        if not any(header in _TITLE_HEADERS for header in headers):
            continue
        header_index = index
        for column, header in enumerate(headers):
            field_name = _HEADER_ALIASES.get(header)
            if field_name and field_name not in columns:
                columns[field_name] = column
        break
    if header_index is None:
        raise ApplicationImportError(
            "No supported CSV header found. Include a Title column; Company, URL, "
            "Applied Date, Source, Description, and Notes are optional.",
            "missing-header",
        )

    header_width = len(records[header_index][1])
    rows: list[ImportRow] = []
    for row_number, values in records[header_index + 1 :]:
        if not any((value or "").strip() for value in values):
            continue
        mapped = {
            field_name: values[index] if index < len(values) else ""
            for field_name, index in columns.items()
        }
        row = _make_row(row_number, mapped, default_source)
        if len(values) > header_width and any(value.strip() for value in values[header_width:]):
            row.errors.append("Row has more values than the CSV header.")
        rows.append(row)
    return rows


def _parse_pipes(text: str, default_source: str) -> list[ImportRow]:
    rows: list[ImportRow] = []
    for row_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("|", len(_PIPE_FIELDS) - 1)
        parts.extend([""] * (len(_PIPE_FIELDS) - len(parts)))
        values = dict(zip(_PIPE_FIELDS, parts, strict=True))
        rows.append(_make_row(row_number, values, default_source))
    return rows


def parse_application_import(text: str, default_source: str = "") -> list[ImportRow]:
    if not text or not text.strip():
        raise ApplicationImportError("Upload a file or paste application rows first.", "empty")
    _utf8(text)
    _utf8(default_source)
    if len(text) > MAX_IMPORT_CHARS:
        raise ApplicationImportError(
            f"Import text is limited to {MAX_IMPORT_CHARS:,} characters.", "too-large"
        )
    if len(_single_line(default_source)) > 80:
        raise ApplicationImportError("Source is limited to 80 characters.", "invalid-source")

    first_line = next(
        (
            line
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ),
        "",
    )
    # A comma inside "Acme, Inc" must not route pipe-separated data to the
    # CSV parser. A recognizable CSV title header wins even if another header
    # cell contains a pipe. Comment lines do not decide the format.
    first_delimiter = next((d for d in ("\t", ";", ",") if d in first_line), ",")
    try:
        first_cells = next(csv.reader([first_line], delimiter=first_delimiter))
    except (csv.Error, StopIteration):
        first_cells = [first_line]
    has_csv_title = any(_header(cell) in _TITLE_HEADERS for cell in first_cells)
    looks_like_pipes = "|" in first_line and not has_csv_title
    looks_like_csv = not looks_like_pipes and (
        any(delimiter in first_line for delimiter in (",", "\t", ";")) or has_csv_title
    )
    rows = (
        _parse_pipes(text, default_source)
        if looks_like_pipes
        else _parse_csv(text, default_source)
        if looks_like_csv
        else _parse_pipes(text, default_source)
    )
    if not rows:
        raise ApplicationImportError("No application rows found in that data.", "no-rows")
    if len(rows) > MAX_IMPORT_ROWS:
        raise ApplicationImportError(
            f"Import at most {MAX_IMPORT_ROWS:,} rows at a time; this file has {len(rows):,}.",
            "too-many-rows",
        )
    return rows


def _mark_duplicates(
    rows: list[ImportRow], existing_jobs: list[tuple[int, str, str, str]]
) -> None:
    existing_urls: dict[str, int] = {}
    # Identity matches also record whether the other side has a URL. If either
    # side lacks one, title + company is a hard duplicate in both directions;
    # two different URLs are only a warning because they may be distinct jobs.
    existing_identities: dict[str, tuple[int, bool]] = {}
    for job_id, url, title, company in existing_jobs:
        key = _url_key(url)
        if key:
            existing_urls.setdefault(key, job_id)
        identity = _identity_key(title, company)
        if title:
            existing_identities.setdefault(identity, (job_id, bool(key)))

    seen_urls: dict[str, int] = {}
    seen_identities: dict[str, tuple[int, bool]] = {}
    for row in rows:
        if row.errors:
            continue
        identity_seen = seen_identities.get(row.identity_key)
        identity_existing = existing_identities.get(row.identity_key)
        if row.url_key:
            if row.url_key in existing_urls:
                row.duplicate = f"Already tracked as job #{existing_urls[row.url_key]}."
                row.duplicate_kind = "existing"
            elif row.url_key in seen_urls:
                row.duplicate_of = seen_urls[row.url_key]
                row.duplicate = f"Duplicate of row {row.duplicate_of} in this import."
                row.duplicate_kind = "input"
            elif identity_existing is not None:
                job_id, other_has_url = identity_existing
                if not other_has_url:
                    row.duplicate = (
                        f"Already tracked as job #{job_id} (matched title and company; "
                        "one row has no URL)."
                    )
                    row.duplicate_kind = "existing"
                else:
                    row.warnings.append(
                        f"Possible duplicate of job #{job_id}: same title and company, different URL."
                    )
            elif identity_seen is not None:
                seen_row, other_has_url = identity_seen
                if not other_has_url:
                    row.duplicate_of = seen_row
                    row.duplicate = (
                        f"Duplicate of row {seen_row} in this import (matched title and company; "
                        "one row has no URL)."
                    )
                    row.duplicate_kind = "input"
                else:
                    row.warnings.append(
                        f"Possible duplicate of row {seen_row}: same title and company, different URL."
                    )
            seen_urls.setdefault(row.url_key, row.row)
        elif identity_existing is not None:
            job_id, _ = identity_existing
            row.duplicate = (
                f"Already tracked as job #{job_id} (matched title and company; one row has no URL)."
            )
            row.duplicate_kind = "existing"
        elif identity_seen is not None:
            seen_row, _ = identity_seen
            row.duplicate_of = seen_row
            row.duplicate = (
                f"Duplicate of row {seen_row} in this import (matched title and company; "
                "one row has no URL)."
            )
            row.duplicate_kind = "input"
        seen_identities.setdefault(row.identity_key, (row.row, bool(row.url_key)))


def _existing_jobs(db: Session, user: User) -> list[tuple[int, str, str, str]]:
    # Descriptions and notes can be large; duplicate checks need only identity.
    rows = db.execute(
        select(JobPost.id, JobPost.url, JobPost.title, JobPost.company).where(
            JobPost.user_id == user.id
        )
    ).all()
    return [tuple(row) for row in rows]


def find_duplicate_job(
    db: Session, user: User, title: str, company: str, url: str
) -> dict | None:
    """Return the strongest matching job for a single-capture duplicate guard.

    This is read-only and uses the same identity rules as batch imports. Exact
    normalized URLs rank above title/company matches; different URLs with the
    same title and company remain only a ``possible`` match. The caller still
    decides whether to open the existing job or create an intentional duplicate.
    """
    candidate_url = _url_key(url) if url and url.strip() else ""
    candidate_identity = _identity_key(title, company) if title and title.strip() else ""
    rows = db.execute(
        select(
            JobPost.id,
            JobPost.url,
            JobPost.title,
            JobPost.company,
            JobPost.status,
        )
        .where(JobPost.user_id == user.id)
        .order_by(JobPost.updated_at.desc())
    ).all()

    best_rank = 0
    best: dict | None = None
    for job_id, job_url, job_title, job_company, status in rows:
        other_url = _url_key(job_url or "")
        rank = 0
        kind = ""
        if candidate_url and other_url == candidate_url:
            rank, kind = 3, "url"
        elif candidate_identity and candidate_identity == _identity_key(
            job_title, job_company
        ):
            if not candidate_url or not other_url:
                rank, kind = 2, "identity"
            else:
                rank, kind = 1, "possible"
        if rank > best_rank:
            best_rank = rank
            best = {
                "id": job_id,
                "title": job_title,
                "company": job_company,
                "status": status,
                "url": job_url or "",
                "kind": kind,
            }
    return best


def payload_hash(text: str, default_source: str) -> str:
    """Integrity hash binding a commit to the exact previewed payload.

    This is not a permission token; the existing job-creation API remains a
    separate explicit path. It prevents accidental stale-row/text mismatches.
    """
    digest = hashlib.sha256()
    for value in (text, default_source):
        encoded = _utf8(value)
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
    return digest.hexdigest()


def preview_application_import(db: Session, user: User, text: str, default_source: str) -> dict:
    rows = parse_application_import(text, default_source)
    _mark_duplicates(rows, _existing_jobs(db, user))
    return {
        "preview_hash": payload_hash(text, default_source),
        "rows": [row.as_dict() for row in rows],
        "row_count": len(rows),
        "importable_count": sum(not row.errors and not row.duplicate for row in rows),
        "duplicate_count": sum(bool(row.duplicate) for row in rows),
        "invalid_count": sum(bool(row.errors) for row in rows),
    }


def _insert_import_jobs(db: Session, values: list[dict]) -> list[int]:
    """Insert reviewed jobs in bounded batches and return their database IDs.

    A multi-row INSERT avoids the remote round trip incurred by every ORM
    flush. RETURNING preserves the existing created_ids response without a
    second query. Older dialects without RETURNING retain the ORM fallback;
    all batches remain in the caller's single transaction.
    """
    created_ids: list[int] = []
    dialect = db.get_bind().dialect
    supports_returning = bool(
        getattr(dialect, "insert_returning", False)
        or getattr(dialect, "supports_returning", False)
    )
    for start in range(0, len(values), _IMPORT_INSERT_BATCH_SIZE):
        batch = values[start : start + _IMPORT_INSERT_BATCH_SIZE]
        if supports_returning:
            result = db.execute(insert(JobPost).values(batch).returning(JobPost.id))
            created_ids.extend(result.scalars().all())
        else:
            jobs = [JobPost(**item) for item in batch]
            db.add_all(jobs)
            db.flush()
            created_ids.extend(job.id for job in jobs)
    return created_ids


def commit_application_import(
    db: Session,
    user: User,
    text: str,
    default_source: str,
    selected_rows: list[int],
    preview_hash: str,
) -> dict:
    if not hmac.compare_digest(payload_hash(text, default_source), preview_hash):
        raise ApplicationImportError(
            "The import data changed after preview. Preview the current data again.",
            "stale-preview",
        )
    rows = parse_application_import(text, default_source)
    selected = set(selected_rows)
    known_rows = {row.row for row in rows}
    candidates = [row for row in rows if row.row in selected]
    _mark_duplicates(candidates, _existing_jobs(db, user))

    now = utcnow()
    created_ids: list[int] = []
    pending_values: list[dict] = []
    skipped: list[dict] = []
    try:
        for row in candidates:
            if row.errors:
                skipped.append({"row": row.row, "reason": " ".join(row.errors)})
                continue
            if row.duplicate:
                skipped.append({"row": row.row, "reason": row.duplicate})
                continue
            # A supplied calendar date stays date-only in history. This marks
            # it as all-day and prevents local-time tooltips shifting the day.
            applied_at = row.applied_on or now.isoformat()
            pending_values.append(
                {
                    "user_id": user.id,
                    "title": row.title,
                    "company": row.company,
                    "source": row.source,
                    "url": row.url,
                    "description": row.description,
                    "notes": row.notes,
                    "status": "applied",
                    "status_history": json.dumps(
                        [{"status": "applied", "at": applied_at}]
                    ),
                    "created_at": now,
                    "updated_at": now,
                }
            )
        # Use real multi-row INSERTs rather than one remote round trip per
        # application. The caller's single transaction still rolls back all
        # batches together on any failure.
        created_ids.extend(_insert_import_jobs(db, pending_values))
        for row_number in sorted(selected - known_rows):
            skipped.append({"row": row_number, "reason": "Row not found; preview the data again."})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {
        "created_ids": created_ids,
        "created_count": len(created_ids),
        "skipped": skipped,
        "skipped_count": len(skipped),
    }
