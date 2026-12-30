# ADR-0002: Job post ingestion with manual paste first and a connector layer for job boards

## Status

Accepted. Amended by "Amendment: link import" below, which adds server-side
scraping of a pasted URL as a convenience path. Manual paste remains the
guaranteed path and the fallback for every failure.

## Context

Users want to save job posts from LinkedIn, Indeed, JobStreet, and other boards. The requested direction was to get MCP (Model Context Protocol) servers for these boards and use them for ingestion.

The core problem: large job boards restrict scraping and automated access in their terms of service, and most do not offer public APIs for this use. Building v1 on automated imports from any specific board is risky. The product must work with no board integration at all.

## Options considered

1. Manual paste only.
2. Direct scraping per board.
3. MCP connector layer: standard connectors, including MCP servers where they exist and are permitted, behind one internal interface.
4. Board APIs where offered.

## Decision

Manual paste is the guaranteed path and ships first. Behind it we define a single connector interface, and each board gets a connector implementation that uses whatever that board permits: MCP servers when they exist and are allowed, official APIs where available, and nothing otherwise.

Reasons:

- Pasting a job description takes seconds and cannot break. It keeps v1 independent of third party terms.
- One connector interface means adding a board does not change the app. The MCP direction fits here as an implementation choice per board, not the architecture itself.
- Public MCP servers for job boards are young and change often. Treating them as replaceable connectors protects the app from that churn.

## Consequences

- The job post model stores source and link regardless of how the post arrived.
- Each connector declares what it needs from the user (for example an API key for an MCP server or board API) and reports clearly when it cannot fetch a post.
- Before building any board connector, we check that board's terms and document the check in this file.
- Marketing should not promise automatic import from specific boards in v1.

## Amendment: link import

### What changed

Users can now paste a job post URL and the server fetches and parses it,
prefilling the add-job form. This is a convenience path layered on top of
manual paste, not a replacement for it.

### Why

Paste-a-link was the single most requested convenience, and it can be built
without committing to any board's terms: the user opens the page themselves
and supplies the URL, which is the same act as copying the text by hand. We
fetch one page the user is already looking at, at their request, once.

### How it works

`app/scraper.py` reads a page in order of reliability:

1. schema.org `JobPosting` JSON-LD. LinkedIn, Kalibrr, Greenhouse and most
   modern career sites publish this for Google Jobs, so it is the most stable
   source and the one that survives markup changes.
2. Open Graph and meta tags for title and company.
3. Site-specific selectors for LinkedIn, Indeed, JobStreet, Kalibrr, Glassdoor.
4. Generic heuristics, then the `<title>` pattern (`"… Job Openings at Acme"`).

Nothing is saved automatically. The scrape only fills the form, so the user
reviews and confirms. A bad parse cannot pollute the tracker.

### Security: this is an SSRF surface

The server fetches a URL chosen by a user, which is a classic way to reach
internal services. Mitigations, all enforced in `validate_url` and
`fetch_html`:

- only `http` and `https`, checked **before** a missing scheme is defaulted to
  `https://` (otherwise `file:///etc/passwd` becomes
  `https://file:///etc/passwd` and passes);
- DNS resolution is checked against private, loopback, link-local and reserved
  ranges;
- redirects are followed manually, re-validating **every hop**;
- responses are capped at 3 MB and 12 seconds;
- only HTML and XML content types are accepted.

Covered by `tests/test_scraper.py::test_unsafe_urls_are_rejected`.

### Known limits, measured

Tested against live pages while building this:

| Board | Result |
| --- | --- |
| LinkedIn | Works. Full description via JSON-LD. |
| Kalibrr | Works. Description and company. |
| Greenhouse | Works. |
| JobStreet | Blocked, HTTP 403 (Cloudflare challenge). |
| Indeed | Blocked, HTTP 401 (bot challenge). |

Boards that require JavaScript or a bot challenge cannot be read by a plain
HTTP client. When that happens the API returns a `reason` and a message that
names the board and tells the user to paste the description. The UI shows that
message verbatim. **We never return a half-empty form and call it success.**

The bookmarklet remains available as a second path for pages the server cannot
fetch, because it runs in the user's own browser session.

### Consequences

- `beautifulsoup4` and `lxml` are now runtime dependencies.
- A scrape can take up to 12 seconds, which fits the 60 second function limit
  but is slow enough that the UI must show progress. It does.
- If a board changes its markup, the JSON-LD path usually still works. The
  selector path is the fragile one and is the last resort.
- Terms of service still matter. This fetches one page at a user's explicit
  request; it is not crawling, and it must not become crawling. Any future
  batch or scheduled import needs a fresh terms review recorded here.

## Amendment: batch browser import terms review (2026-12-29)

### Request

A one-click bookmarklet was proposed for LinkedIn and Indeed **Applied jobs**
pages. It would read the visible application history in the user's logged-in
browser, deduplicate it, and save the reviewed rows as applied.

### Terms checked

- LinkedIn's public User Agreement and crawling terms surfaced restrictions on
  using scripts, browser plugins, add-ons, crawlers, or other automated means
  to scrape or copy data, with automated crawling requiring LinkedIn's express
  permission. LinkedIn blocked a direct automated read of the legal pages, so
  this review uses their public search excerpts rather than claiming a full
  legal interpretation.
- Indeed's public Terms of Service surfaced restrictions on crawling,
  scraping, data mining, and automated extraction. The current US terms also
  prohibit automation, scripting, or bots for the Indeed Apply process outside
  Indeed's official vendors and tooling. The official APIs found are intended
  for employers and approved partners, not general job-seeker history sync.
- LinkedIn offers an official account-data export that can include job
  applications. No equivalent general Indeed job-seeker history export or API
  was found.

### Decision

Do **not** build the proposed batch browser extraction for LinkedIn or Indeed.
User initiation, a logged-in browser session, review before saving, and storing
no board password do not by themselves resolve the stated platform
restrictions. Revisit automated import only if the board provides an official
job-seeker interface or explicit permission for this use.

This does not expand the existing single-post link import into crawling, batch
access, or scheduled sync. Lower-effort alternatives that may be considered
separately are uploading LinkedIn's official export, or importing data the user
explicitly supplies for Indeed (for example a paste or confirmation emails);
each needs its own scope, privacy, and terms review. No alternative has been
implemented by this amendment.

## Amendment: user-supplied batch history import (2026-12-29)

### Decision

Build batch import only from a file or text the user explicitly supplies. The
importer makes no request to LinkedIn, Indeed, or any other job board and asks
for no board credentials. CSV/TSV headers and pipe-separated rows are accepted.

`POST /api/jobs/import/preview` parses the text and returns every row with
errors, warnings, and duplicates, but saves no applications. It also returns a
SHA-256 integrity hash of the exact text and source. `POST /api/jobs/import`
receives that hash, the original text, and selected row numbers; it rejects a
mismatch as `stale-preview`, parses the text again, and creates only selected,
valid, new rows as `applied`. The hash is an accidental-mismatch guard, not a
permission token—the existing explicit job-creation API is unchanged.

Duplicates use a normalized job URL with common tracking parameters removed.
Title + company is a hard fallback when either matching side has no URL, in
either row order. The same title and company at two different URLs produces a
warning, not an automatic skip, because those may be different vacancies.
Duplicate checks always filter by the current user.

Application dates must be ISO or otherwise unambiguous; numeric dates that
could be day-first or month-first are rejected. Spreadsheet numeric date-times
with AM/PM times are also accepted when day/month order is unambiguous. Their
two-digit years follow Excel's default 2029 pivot (00-29 means 2000-2029 and
30-99 means 1930-1999); date-only two-digit years remain rejected. Times are
validated without shifting the supplied calendar day, and date-times containing
commas must be quoted in CSV. A supplied date is stored as a date-only value in
the first `applied` status-history entry, while `created_at` remains the actual
import time. Date-only rendering avoids local-timezone day shifts. Imports are
capped at 1 MB and 1,000 rows.

### Consequences

A LinkedIn official `Job Applications.csv` export can be uploaded directly.
Indeed history still requires data the user supplies, such as a pasted list;
no automatic Indeed sync is promised. Manual single-job paste and link import
remain available. Any future board connection or scheduled sync needs a new
terms review rather than treating this user-supplied importer as permission.

## Amendment: explicit post-apply link metadata (2026-12-30)

### Decision

A single job URL that the user explicitly supplies or captures with the
existing click-initiated bookmarklet/extension can carry import metadata. When
an Indeed URL's `from` parameter contains the explicit `post_apply` marker,
the add form prefills **Applied** and **Indeed** instead of **Interested** and
a country subdomain. It displays a notice that the application date will be
the day the user saves. The user still reviews and confirms every save.

Indeed `from` and `tk` visit-attribution parameters are removed from the
prefilled URL and from the batch importer's URL identity key. The `jk` vacancy
identifier, generic parameters such as `ref`, and parameters on non-Indeed
hosts are preserved. This prevents tracking values from defeating duplicate
detection without collapsing distinct vacancies.

Single-job capture uses a read-only, user-scoped duplicate check with the same
identity rules before creation. The reviewer can open the existing application
or explicitly save an intentional duplicate; different URLs with the same
title and company are labeled only as possible duplicates. This is a warning,
not a database uniqueness constraint.

### Boundary

This adds no background content script, account connection, batch extraction,
crawling, or scheduled sync. It does not relax the review-before-save trust
model or the earlier LinkedIn/Indeed terms decisions. Automatic history import
still requires an official job-seeker interface or explicit platform
permission; Indeed confirmation emails or other user-supplied data remain a
separate scope and privacy review.
