# TrackAJob

Track your job applications and tailor your resume to each job post.

Status: pre-release. See PRD.md for the full vision, PLAN.md for the current
milestone plan, and docs/adr/ for decision records.

## Documentation

| Document | Read it when |
| --- | --- |
| [docs/user-guide.md](docs/user-guide.md) | You want to use the app, screen by screen, with screenshots. |
| [docs/eli5.md](docs/eli5.md) | You are new to this or to building software at all. Plain language, no jargon. |
| [docs/guidelines.md](docs/guidelines.md) | You are about to write or review code. The rules, and why each one exists. |
| [docs/adr/](docs/adr/) | You want to know why a decision was made. |

## Layout

- `app/` FastAPI backend (single Vercel Function; also serves the frontend)
- `web/` React + TypeScript frontend, built with Vite
- `extension/` Chrome extension: save a job post from any board in one click
- `cli/` tailoring spike used on real applications until the in-app flow lands
- `docs/` guidelines, the plain-language guide, and decision records
- `.github/workflows/ci.yml` runs the backend tests and frontend tests/build on every push/PR

## Features

- Application pipeline with status history, notes, and per-application cover
  letter and resume-version linkage ("which version did I send?")
- Follow-up nudges: active applications with no recruiter contact for 7+
  days are flagged and filterable
- Next Actions (`#/next`): prioritized follow-up, interview-stage, and
  incomplete-card queues, with one-click contact logging and date-only snooze
- Statistics: funnel, response/offer rates, follow-ups due, and results
  **per resume version**; CSV export
- In-app preview and export of styled, ATS-safe PDF/DOCX/PNG/JPG
- Recruiter email sync: forward mail to your personal inbound address and the
  tracker updates itself (`/api/inbound/mail`, guarded by `INBOUND_MAIL_SECRET`)
- Resume tailoring against a job post with anti-fabrication guardrails
  (`LLM_API_KEY=mock` runs the whole flow without a real key)

## Local development

Backend (Python 3.12+):

    python -m venv .venv
    .venv/Scripts/activate    # Windows
    pip install -r requirements.txt
    uvicorn app.main:app --reload

The API now runs at http://localhost:8000. GET /api/health is the sanity check.
Without setup it uses a local SQLite file; copy `.env.example` to `.env` and
set `DATABASE_URL` to point it at Postgres or Neon.

Frontend (Node 20+), in a second terminal:

    cd web
    npm install
    npm run dev

Runs at http://localhost:5173 with /api proxied to the backend.

## Frontend structure

- `web/src/App.tsx` app shell: header, nav, auth gate, bookmarklet handoff.
- `web/src/BatchImportPanel.tsx` user-supplied CSV/paste history import with
  row review, duplicate warnings, and explicit selection before saving.
- `web/src/router.ts` hash router. Every screen is a real URL
  (`#/resumes`, `#/resumes/3`, `#/next`, `#/applications?status=applied&q=stripe`), so
  refresh, Back/Forward, and shared links all work.
- `web/src/ui.tsx` design primitives: buttons, fields with accessible
  labels, toasts, confirm dialogs, empty states, status pills.
- `web/src/styles.css` design tokens. Light and dark themes are one token
  swap driven by `prefers-color-scheme`; motion is disabled under
  `prefers-reduced-motion`.
- `web/src/format.ts` all date and number formatting goes through `Intl`.

## API surface the UI relies on

| Method | Path | Purpose |
| --- | --- | --- |
| `PATCH` | `/api/resumes/{id}` | Rename a resume (metadata only, no new version) |
| `DELETE` | `/api/resumes/{id}` | Delete a resume and its versions, unlinking applications |
| `GET` | `/api/resumes/{id}/export/{pdf,docx}?version=N` | Export the latest or a specific version |
| `POST` | `/api/jobs` | Create a job, optionally with an opening `status` |
| `GET` | `/api/jobs/{id}` | Fetch one saved job |
| `POST` | `/api/jobs/import/check-duplicate` | Check one unsaved job against the current user's existing cards |
| `POST` | `/api/jobs/import/preview` | Parse user-supplied CSV/paste history without saving |
| `POST` | `/api/jobs/import` | Import selected reviewed rows as `applied`, skipping duplicates |

## Tailoring spike (cli/)

Requires an OpenAI-compatible API key. Copy `.env.example` to `.env`, then:

    python cli/tailor.py cli/sample/resume.json cli/sample/job.txt --out tailored

Writes `tailored.json` and a rough `tailored.pdf`, prints a change summary,
call duration, token usage, and estimated cost.

## Deployment

One Vercel project, one domain, no CORS:

- `vercel.json` builds `web/` and registers FastAPI at `app/main.py` with a 60
  second max duration.
- `app.main` mounts the built frontend via `app.frontend()`; API routes under
  `/api/` take priority.
- Set `DATABASE_URL` (Neon) as an environment variable in the Vercel project.

When you push to main, Vercel deploys. Deployment details: docs/adr/ADR-0005.
