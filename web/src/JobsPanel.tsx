import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import {
  api,
  BulkDeleteResult,
  errorMessage,
  ResumeContent,
  ResumeOut,
} from './types'
import { DiffView } from './DiffView'
import { BatchImportPanel } from './BatchImportPanel'
import { ApplicationsRail } from './ApplicationsRail'
import { BulkDeleteToolbar } from './BulkDeleteToolbar'
import { pruneSelection, toggleId } from './bulkSelection'
import { bookmarkletUrl } from './bookmarklet'
import { describeJobImport } from './jobImport'
import { updateJobStatus } from './jobStatus'
import {
  defaultSortDirection,
  parseSortChoice,
  SORT_CHOICES,
  sortJobs,
  type SortDirection,
  type SortField,
} from './jobSorting'
import type { ApplicationQueryPatch } from './router'
import {
  isFollowUpDue,
  isSnoozed,
  nextActionKind,
  snoozeDateFromNow,
  utcDateInputValue,
  type NextActionKind,
} from './nextActions'
import {
  formatDateOnly,
  formatDateTime,
  formatNumber,
  formatUsd,
  hostnameOf,
  jobHeading,
  normalizeUrl,
  relativeTime,
} from './format'
import {
  Alert,
  Button,
  ConfirmDialog,
  EmptyState,
  Field,
  Icon,
  Loading,
  STATUSES,
  STATUS_LABELS,
  StatusPill,
  useDebounced,
  useToast,
  type JobStatus,
} from './ui'

type JobStatusEntry = { status: string; at: string }
export type Job = {
  id: number
  title: string
  company: string
  source: string
  url: string
  description: string
  status: JobStatus
  notes: string
  status_history: JobStatusEntry[]
  resume_version_id: number | null
  sent_resume: string | null
  applied_on: string | null
  cover_letter: string
  last_contact_at: string | null
  snoozed_until: string | null
  follow_up_due: boolean
  days_since_contact: number | null
  created_at: string
  updated_at: string
}

type DuplicateMatch = {
  id: number
  title: string
  company: string
  status: JobStatus
  url: string
  kind: 'url' | 'identity' | 'possible'
}

type TailorResponse = {
  resume_id: number
  base_version: number
  base_content: ResumeContent
  version: number
  version_id: number
  content: ResumeContent
  warnings: string[]
  notes: string
  tokens_in: number
  tokens_out: number
  cost_usd: number
}

const emptyForm = {
  title: '',
  company: '',
  source: '',
  url: '',
  description: '',
  notes: '',
  status: 'interested' as JobStatus,
}

const NEXT_ACTION_LABELS: Record<NextActionKind, string> = {
  followup: 'Follow up',
  interview: 'Interview stage',
  incomplete: 'Complete card',
}

const PROMPT_SUGGESTIONS = [
  'Emphasize backend and API work',
  'Rewrite the summary for this role',
  'Shorten to one page',
  'Lead with measurable impact',
]

function lastTouched(job: Job): string {
  // Imported applications can have a historical applied date in status
  // history. "Updated" must describe the tracker edit, not that past event.
  return job.updated_at
}

function JobDescription({ description }: { description: string }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="job-desc" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Job description</summary>
      {open ? <pre>{description}</pre> : null}
    </details>
  )
}

export function JobsPanel({
  resumes,
  pendingImport,
  onImportConsumed,
  statusFilter,
  search,
  sort,
  dir,
  focusJobId,
  onQueryChange,
}: {
  resumes: ResumeOut[]
  pendingImport: Record<string, string> | null
  onImportConsumed: () => void
  statusFilter?: string
  search: string
  sort?: SortField
  dir?: SortDirection
  focusJobId?: number
  onQueryChange: (patch: ApplicationQueryPatch) => void
}) {
  const toast = useToast()
  const [jobs, setJobs] = useState<Job[] | null>(null)
  const [loadError, setLoadError] = useState('')
  const [form, setForm] = useState(emptyForm)
  const [formError, setFormError] = useState('')
  const [adding, setAdding] = useState(false)
  const [actionBusyId, setActionBusyId] = useState<number | null>(null)
  const [addOpen, setAddOpen] = useState(false)
  const [batchOpen, setBatchOpen] = useState(false)
  const [batchBusy, setBatchBusy] = useState(false)
  const [deleting, setDeleting] = useState<Job | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [editing, setEditing] = useState<Job | null>(null)
  const [selectedIds, setSelectedIds] = useState<Set<number>>(() => new Set())
  const [bulkDeleting, setBulkDeleting] = useState<Job[] | null>(null)
  const [bulkDeleteError, setBulkDeleteError] = useState('')
  const actionsLocked = actionBusyId !== null || deleteBusy

  const [tailorJobId, setTailorJobId] = useState<number | null>(null)
  const [tailorResumeId, setTailorResumeId] = useState<number | null>(null)
  const [prompt, setPrompt] = useState('')
  const [tailorError, setTailorError] = useState('')
  // Explicit in-flight flag. Deriving "busy" from result/error state left the
  // button spinning forever whenever the request was never sent.
  const [tailoringJobId, setTailoringJobId] = useState<number | null>(null)
  const [tailorResult, setTailorResult] = useState<TailorResponse | null>(null)
  const [tailorResultJob, setTailorResultJob] = useState<number | null>(null)

  const [copied, setCopied] = useState(false)
  const bmRef = useRef<HTMLAnchorElement>(null)
  const searchRef = useRef<HTMLInputElement>(null)

  // Paste-a-link import: the primary path. The bookmarklet stays available
  // as a fallback for boards that block server-side fetching.
  const [importUrl, setImportUrl] = useState('')
  const [importing, setImporting] = useState(false)
  const [importError, setImportError] = useState('')
  const [importWarnings, setImportWarnings] = useState<string[]>([])
  const [duplicate, setDuplicate] = useState<DuplicateMatch | null>(null)

  const filter = (statusFilter ?? 'all') as JobStatus | 'all' | 'followup' | 'next'
  const [today, setToday] = useState(() => utcDateInputValue())
  const debouncedSearch = useDebounced(search, 150)
  const sortField = sort ?? 'updated'
  const sortDirection = dir ?? defaultSortDirection(sortField)
  const sortChoice = `${sortField}:${sortDirection}`

  // Time-based queues must also expire while the tab stays open overnight.
  useEffect(() => {
    const refreshToday = () => setToday(utcDateInputValue())
    const timer = window.setInterval(refreshToday, 60_000)
    window.addEventListener('focus', refreshToday)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', refreshToday)
    }
  }, [])

  // React blocks javascript: URLs in JSX hrefs (a security measure), so the
  // drag handle gets its URL attached natively after mount; clicking the
  // handle copies the code with instructions instead.
  useEffect(() => {
    bmRef.current?.setAttribute('href', bookmarkletUrl(window.location.origin))
  }, [])

  useEffect(() => {
    if (resumes.length > 0 && tailorResumeId == null) setTailorResumeId(resumes[0].id)
  }, [resumes, tailorResumeId])

  const loadJobs = useRef(async () => {
    try {
      setJobs(await api<Job[]>('/api/jobs'))
      setLoadError('')
    } catch (e) {
      setLoadError(errorMessage(e))
      setJobs([])
    }
  })

  useEffect(() => {
    void loadJobs.current()
  }, [])

  // Bookmarklet handoff: App.tsx collects the scraped job from the opener
  // window (messages are only accepted while the #importing hash is set),
  // and this effect consumes it once, prefilling the add form.
  useEffect(() => {
    if (!pendingImport) return
    const j = pendingImport
    const imported = describeJobImport(j.url || '')
    setForm({
      title: (j.title || '').slice(0, 200),
      company: (j.company || '').slice(0, 150),
      source: imported.source,
      url: imported.url.slice(0, 500),
      description: (j.description || '').slice(0, 50000),
      notes: '',
      status: imported.status,
    })
    setImportError('')
    setImportWarnings(imported.warnings)
    setAddOpen(true)
    onImportConsumed()
    toast(
      imported.status === 'applied'
        ? 'Application imported as Applied. Review and save.'
        : 'Job details imported. Check them and save.',
      'success'
    )
    window.setTimeout(() => {
      document.getElementById('add-job-title')?.focus()
    }, 50)
  }, [pendingImport, onImportConsumed, toast])

  // Deep link to one job: open its tailor panel and scroll it into view.
  useEffect(() => {
    if (!focusJobId || !jobs) return
    const job = jobs.find((j) => j.id === focusJobId)
    if (!job) return
    setTailorJobId(focusJobId)
    window.setTimeout(() => {
      document.getElementById(`job-${focusJobId}`)?.scrollIntoView({ block: 'center' })
    }, 60)
  }, [focusJobId, jobs])

  async function copyBookmarklet() {
    try {
      await navigator.clipboard.writeText(bookmarkletUrl(window.location.origin))
      setCopied(true)
      toast('Bookmarklet copied. Paste it as the URL of a new bookmark.', 'success')
      window.setTimeout(() => setCopied(false), 4000)
    } catch {
      toast('Could not copy. Drag the button to your bookmarks bar instead.', 'error')
    }
  }

  /** Fetches the posting server side and fills the form for review. Nothing
   * is saved here: the user still confirms, so a bad scrape cannot pollute
   * the tracker. */
  async function importFromUrl(e?: FormEvent) {
    e?.preventDefault()
    const url = importUrl.trim()
    if (!url || importing) return
    setImporting(true)
    setImportError('')
    setImportWarnings([])
    try {
      const scraped = await api<{
        title: string
        company: string
        location: string
        description: string
        url: string
        source: string
        salary: string
        employment_type: string
        posted: string
        warnings: string[]
      }>('/api/jobs/scrape', {
        method: 'POST',
        body: JSON.stringify({ url }),
      })
      const imported = describeJobImport(scraped.url || url, url)
      setForm({
        title: (scraped.title || '').slice(0, 200),
        company: (scraped.company || '').slice(0, 150),
        source: (scraped.source || imported.source).slice(0, 80),
        url: imported.url.slice(0, 500),
        description: (scraped.description || '').slice(0, 50000),
        notes: '',
        status: imported.status,
      })
      setImportWarnings([...(scraped.warnings ?? []), ...imported.warnings])
      setAddOpen(true)
      toast(
        imported.status === 'applied'
          ? `Imported “${scraped.title || 'application'}” as Applied. Review and save.`
          : scraped.title
            ? `Imported “${scraped.title}”. Review and save.`
            : 'Imported. Review the details and save.',
        'success'
      )
    } catch (err) {
      // The API returns {reason, message} so the UI can give a next step.
      const message = errorMessage(err)
      setImportError(message)
    } finally {
      setImporting(false)
    }
  }

  async function addJob(e: FormEvent) {
    e.preventDefault()
    await submitJob(false)
  }

  async function submitJob(allowDuplicate: boolean) {
    if (!form.title.trim()) {
      setFormError('A role title is required.')
      document.getElementById('add-job-title')?.focus()
      return
    }
    setAdding(true)
    setFormError('')
    try {
      const url = normalizeUrl(form.url)
      if (!allowDuplicate) {
        const checked = await api<{ match: DuplicateMatch | null }>(
          '/api/jobs/import/check-duplicate',
          {
            method: 'POST',
            body: JSON.stringify({
              title: form.title.trim(),
              company: form.company.trim(),
              url,
            }),
          }
        )
        if (checked.match) {
          setDuplicate(checked.match)
          return
        }
      }
      const created = await api<Job>('/api/jobs', {
        method: 'POST',
        body: JSON.stringify({ ...form, url }),
      })
      setJobs((js) => [created, ...(js ?? [])])
      setForm(emptyForm)
      setDuplicate(null)
      setAddOpen(false)
      toast(`Saved “${jobHeading(created.title, created.company)}”.`, 'success')
      onQueryChange({ status: 'all', job: undefined })
    } catch (err) {
      setFormError(errorMessage(err))
    } finally {
      setAdding(false)
    }
  }

  function openExistingDuplicate() {
    const match = duplicate
    if (!match) return
    const existing = jobs?.find((job) => job.id === match.id)
    setDuplicate(null)
    setAddOpen(false)
    if (existing) {
      setEditing(existing)
      return
    }
    onQueryChange({ status: 'all', job: match.id })
  }

  async function patch(id: number, data: Partial<Job>): Promise<Job | null> {
    try {
      const updated = await api<Job>(`/api/jobs/${id}`, {
        method: 'PATCH',
        body: JSON.stringify(data),
      })
      setJobs((js) => (js ?? []).map((j) => (j.id === id ? updated : j)))
      return updated
    } catch (e) {
      toast(errorMessage(e), 'error')
      return null
    }
  }

  async function changeStatus(job: Job, next: JobStatus) {
    const applyStatus = (status: JobStatus) =>
      setJobs((js) => (js ?? []).map((j) => (j.id === job.id ? { ...j, status } : j)))
    const result = await updateJobStatus(
      job,
      next,
      actionsLocked,
      () =>
        api<Job>(`/api/jobs/${job.id}`, {
          method: 'PATCH',
          body: JSON.stringify({ status: next }),
        }),
      {
        onPendingChange: setActionBusyId,
        onOptimistic: (changed) => applyStatus(changed.status),
        onSuccess: (updated) =>
          setJobs((js) => (js ?? []).map((j) => (j.id === job.id ? updated : j))),
        onRollback: (previous) => applyStatus(previous.status),
      }
    )
    if (!result) return
    if (result.ok) {
      toast(`Moved to ${STATUS_LABELS[next].toLowerCase()}.`, 'success')
    } else {
      toast(
        `Status restored to ${STATUS_LABELS[job.status].toLowerCase()}. ${errorMessage(result.error)}`,
        'error'
      )
    }
  }

  async function runJobAction(id: number, data: Partial<Job>, message: string) {
    if (actionsLocked) return
    setActionBusyId(id)
    try {
      const updated = await patch(id, data)
      if (updated) toast(message, 'success')
    } finally {
      setActionBusyId(null)
    }
  }

  async function confirmDelete() {
    if (!deleting || actionsLocked) return
    setDeleteBusy(true)
    try {
      await api(`/api/jobs/${deleting.id}`, { method: 'DELETE' })
      setJobs((js) => (js ?? []).filter((j) => j.id !== deleting.id))
      toast('Application deleted.', 'success')
      setDeleting(null)
    } catch (e) {
      toast(errorMessage(e), 'error')
    } finally {
      setDeleteBusy(false)
    }
  }

  async function runTailor(jobId: number) {
    if (tailorResumeId == null) {
      setTailorError('Choose a resume to tailor first.')
      return
    }
    setTailorError('')
    setTailorResult(null)
    setTailorResultJob(jobId)
    setTailoringJobId(jobId)
    try {
      const r = await api<TailorResponse>(`/api/resumes/${tailorResumeId}/tailor`, {
        method: 'POST',
        body: JSON.stringify({ job_id: jobId, prompt }),
      })
      setTailorResult(r)
      toast(`Tailored version ${r.version} is ready.`, 'success')
    } catch (e) {
      setTailorError(errorMessage(e))
      setTailorResult(null)
    } finally {
      setTailoringJobId(null)
    }
  }

  async function markAppliedWith(job: Job, versionId: number, version: number) {
    const updated = await patch(job.id, { status: 'applied', resume_version_id: versionId })
    if (updated) {
      toast(`Marked applied with version ${version}.`, 'success')
      setTailorResult(null)
      setTailorResultJob(null)
      setTailorJobId(null)
    }
  }

  async function revertTailored(resumeId: number, baseVersion: number) {
    try {
      await api(`/api/resumes/${resumeId}/revert`, {
        method: 'POST',
        body: JSON.stringify({ version: baseVersion }),
      })
      toast(`Reverted to version ${baseVersion}.`, 'success')
      setTailorResult(null)
      setTailorResultJob(null)
    } catch (e) {
      toast(errorMessage(e), 'error')
    }
  }

  const counts = useMemo(() => {
    const base: Record<string, number> = { all: jobs?.length ?? 0, followup: 0 }
    for (const s of STATUSES) base[s] = 0
    for (const j of jobs ?? []) {
      base[j.status] = (base[j.status] ?? 0) + 1
      if (isFollowUpDue(j, today)) base.followup += 1
    }
    return base
  }, [jobs, today])

  const nextCounts = useMemo(() => {
    const base: Record<NextActionKind | 'next' | 'snoozed', number> = {
      next: 0,
      followup: 0,
      interview: 0,
      incomplete: 0,
      snoozed: 0,
    }
    for (const j of jobs ?? []) {
      if (isSnoozed(j, today)) base.snoozed += 1
      const action = nextActionKind(j, today)
      if (action) {
        base.next += 1
        base[action] += 1
      }
    }
    return base
  }, [jobs, today])

  const filtered = useMemo(() => {
    const q = debouncedSearch.trim().toLowerCase()
    return (jobs ?? []).filter((j) => {
      if (filter === 'next' && !nextActionKind(j, today)) return false
      if (filter === 'followup' && !isFollowUpDue(j, today)) return false
      if (
        filter !== 'all' &&
        filter !== 'followup' &&
        filter !== 'next' &&
        j.status !== filter
      ) {
        return false
      }
      if (!q) return true
      return [j.title, j.company, j.source, j.notes, j.cover_letter, j.description]
        .join(' ')
        .toLowerCase()
        .includes(q)
    })
  }, [jobs, filter, debouncedSearch, today])

  const shown = useMemo(
    () => sortJobs(filtered, sortField, sortDirection),
    [filtered, sortField, sortDirection]
  )

  useEffect(() => {
    setSelectedIds((current) => pruneSelection(current, filtered))
  }, [filtered])

  function toggleJob(id: number) {
    setSelectedIds((current) => pruneSelection(toggleId(current, id), shown))
  }

  function openBulkDelete(ids: number[]) {
    if (actionsLocked || ids.length === 0) return
    const idSet = new Set(ids)
    const selected = shown.filter((job) => idSet.has(job.id))
    if (selected.length !== ids.length) {
      toast('That selection is out of date. Review the current list and try again.', 'error')
      return
    }
    setBulkDeleteError('')
    setBulkDeleting(selected)
  }

  async function confirmBulkDelete() {
    if (!bulkDeleting || actionsLocked) return
    const ids = bulkDeleting.map((job) => job.id)
    let deleteSucceeded = false
    setDeleteBusy(true)
    setBulkDeleteError('')
    try {
      const result = await api<BulkDeleteResult>('/api/jobs/bulk-delete', {
        method: 'POST',
        body: JSON.stringify({ ids }),
      })
      deleteSucceeded = true
      const deleted = new Set(ids)
      setJobs((current) => (current ?? []).filter((job) => !deleted.has(job.id)))
      setSelectedIds(new Set())
      setBulkDeleting(null)
      toast(
        `Deleted ${result.deleted_count} application${result.deleted_count === 1 ? '' : 's'}.`,
        'success'
      )
    } catch (e) {
      if (deleteSucceeded) {
        toast(`Delete succeeded, but the list could not be updated. ${errorMessage(e)}`, 'error')
      } else {
        setBulkDeleteError(`${errorMessage(e)} No applications were deleted.`)
      }
    } finally {
      setDeleteBusy(false)
    }
  }

  const activeCount = counts.applied + counts.interview + counts.offer
  const isEmpty = jobs !== null && jobs.length === 0
  const bulkDeleteCount = bulkDeleting?.length ?? 0
  const bulkDeleteNoun = bulkDeleteCount === 1 ? 'application' : 'applications'

  return (
    <div className="page applications-page">
      <div className="page-head">
        <div>
          <span className="eyebrow">{filter === 'next' ? 'Today' : 'Pipeline'}</span>
          <h1>{filter === 'next' ? 'Next actions' : 'Applications'}</h1>
          <p>
            {filter === 'next'
              ? 'Follow-ups due, interview-stage cards, and details to complete.'
              : 'Every job you are tracking, with the resume version you sent.'}
          </p>
        </div>
        <div className="cluster">
          <Button
            loading={batchBusy}
            onClick={() => {
              setAddOpen(false)
              setBatchOpen(true)
            }}
          >
            Import history
          </Button>
          <Button
            variant="accent"
            loading={adding || importing}
            onClick={() => {
              // Open, never toggle: closing a half-filled form from the header
              // is a surprise. The panel has its own Close control.
              setBatchOpen(false)
              setAddOpen(true)
              window.setTimeout(() => document.getElementById('add-job-title')?.focus(), 50)
            }}
          >
            Add job post
          </Button>
        </div>
      </div>

      {filter === 'next' && (
        <section className="next-actions-summary" aria-label="Next action totals">
          <div className="stat-row">
            <div className="stat">
              <div className="stat-value">{nextCounts.followup}</div>
              <div className="stat-label">Follow-ups due</div>
            </div>
            <div className="stat">
              <div className="stat-value">{nextCounts.interview}</div>
              <div className="stat-label">Interview stage</div>
            </div>
            <div className="stat">
              <div className="stat-value">{nextCounts.incomplete}</div>
              <div className="stat-label">Complete card</div>
            </div>
            <div className="stat">
              <div className="stat-value">{nextCounts.snoozed}</div>
              <div className="stat-label">Snoozed</div>
            </div>
          </div>
          <p className="next-actions-note">
            {nextCounts.next === 0
              ? 'No actions waiting.'
              : `${nextCounts.next} ${nextCounts.next === 1 ? 'action' : 'actions'} waiting.`}
            {nextCounts.snoozed > 0
              ? ` ${nextCounts.snoozed} snoozed; open All to unsnooze.`
              : ''}
          </p>
        </section>
      )}

      {filter !== 'next' && !isEmpty && (
        <div className="stat-row">
          <div className="stat">
            <div className="stat-value">{counts.all}</div>
            <div className="stat-label">Tracked</div>
          </div>
          <div className="stat">
            <div className="stat-value">{activeCount}</div>
            <div className="stat-label">Active</div>
          </div>
          <div className="stat">
            <div className="stat-value">{counts.interview}</div>
            <div className="stat-label">Interviewing</div>
          </div>
          <div className="stat">
            <div className="stat-value">{counts.offer}</div>
            <div className="stat-label">Offers</div>
          </div>
        </div>
      )}

      <BatchImportPanel
        open={batchOpen}
        onOpenChange={setBatchOpen}
        onBusyChange={setBatchBusy}
        onImported={async () => {
          await loadJobs.current()
        }}
      />

      <details
        className="card add-panel"
        open={addOpen}
        onToggle={(e) => setAddOpen(e.currentTarget.open)}
        id="add-job"
      >
        <summary>
          Add a job post
          <Button
            size="sm"
            variant="ghost"
            className="btn-fit add-panel-close"
            onClick={(e) => {
              // The summary itself toggles; keep this click from re-opening it.
              e.preventDefault()
              e.stopPropagation()
              setAddOpen(false)
            }}
          >
            Close
          </Button>
        </summary>
        <form className="add-form" onSubmit={addJob} noValidate>
          {/* Primary path: paste a link and let the server read the posting. */}
          <div className="import-bar">
            <Field
              label="Import from a link"
              hint="Paste a job post URL and we fill in the details. Works on LinkedIn, Kalibrr, Greenhouse and most career sites."
            >
              {(p) => (
                <input
                  {...p}
                  type="url"
                  value={importUrl}
                  onChange={(e) => setImportUrl(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault()
                      void importFromUrl()
                    }
                  }}
                  placeholder="https://www.linkedin.com/jobs/view/…"
                  spellCheck={false}
                  autoComplete="off"
                />
              )}
            </Field>
            <Button
              variant="primary"
              loading={importing}
              disabled={!importUrl.trim()}
              onClick={() => void importFromUrl()}
            >
              {importing ? 'Importing…' : 'Import'}
            </Button>
          </div>

          <div className="import-hint">
            <span>Supported:</span>
            {['LinkedIn', 'Kalibrr', 'JobStreet', 'Indeed', 'Greenhouse', 'Lever', 'any career site'].map(
              (board) => (
                <span className="import-board" key={board}>
                  {board}
                </span>
              )
            )}
          </div>

          {importError && <Alert tone="warn">{importError}</Alert>}
          {importWarnings.length > 0 && (
            <Alert tone="info">{importWarnings.join(' ')}</Alert>
          )}

          <details className="bookmarklet-box">
            <summary>Or save jobs with a bookmark</summary>
            <p>
              Drag the button below to your bookmarks bar (show it with Ctrl+Shift+B), open a
              job on any site, then click the bookmark.
            </p>
            <a
              ref={bmRef}
              className="bookmarklet-link"
              onClick={(e) => {
                e.preventDefault()
                void copyBookmarklet()
              }}
              title="Drag me to your bookmarks bar. Clicking copies the code instead."
            >
              <span aria-hidden="true">＋</span> Save to TrackAJob
            </a>
            <p className="muted">
              {copied
                ? 'Copied. Create a new bookmark and paste it as the URL.'
                : 'Prefer not to drag? Click the button to copy the code, then add a bookmark and paste it as the URL.'}
            </p>
          </details>

          <div className="field-grid">
            <Field label="Role title" error={formError && !form.title.trim() ? formError : undefined}>
              {(p) => (
                <input
                  {...p}
                  id="add-job-title"
                  value={form.title}
                  onChange={(e) => setForm({ ...form, title: e.target.value })}
                  placeholder="Backend Developer…"
                  maxLength={200}
                  required
                />
              )}
            </Field>
            <Field label="Company">
              {(p) => (
                <input
                  {...p}
                  value={form.company}
                  onChange={(e) => setForm({ ...form, company: e.target.value })}
                  placeholder="Acme Inc…"
                  maxLength={150}
                />
              )}
            </Field>
            <Field label="Source">
              {(p) => (
                <input
                  {...p}
                  value={form.source}
                  onChange={(e) => setForm({ ...form, source: e.target.value })}
                  placeholder="LinkedIn, referral…"
                  maxLength={80}
                  list="job-sources"
                />
              )}
            </Field>
            <datalist id="job-sources">
              <option value="LinkedIn" />
              <option value="Indeed" />
              <option value="JobStreet" />
              <option value="Referral" />
              <option value="Company site" />
            </datalist>
            <Field label="Status">
              {(p) => (
                <select
                  {...p}
                  value={form.status}
                  onChange={(e) => setForm({ ...form, status: e.target.value as JobStatus })}
                >
                  {STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {STATUS_LABELS[s]}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          </div>

          <Field label="Link" hint="Optional. Used for the “open posting” link.">
            {(p) => (
              <input
                {...p}
                type="url"
                value={form.url}
                onChange={(e) => setForm({ ...form, url: e.target.value })}
                placeholder="https://…"
                maxLength={500}
              />
            )}
          </Field>

          <Field
            label="Job description"
            hint="Paste the full post. Tailoring works from this text, so more detail is better."
          >
            {(p) => (
              <textarea
                {...p}
                rows={6}
                value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
                placeholder="Paste the full job post here…"
                maxLength={50000}
              />
            )}
          </Field>

          {formError && form.title.trim() && <Alert tone="error">{formError}</Alert>}

          <div className="cluster">
            <Button type="submit" variant="primary" loading={adding}>
              {adding ? 'Saving…' : 'Save job'}
            </Button>
            <Button
              onClick={() => {
                setForm(emptyForm)
                setFormError('')
              }}
              disabled={adding}
            >
              Clear
            </Button>
          </div>
        </form>
      </details>

      {loadError && <Alert tone="error">{loadError}</Alert>}

      {jobs === null ? (
        <Loading label="Loading applications…" />
      ) : isEmpty ? (
        <EmptyState
          icon="briefcase"
          title="No applications yet"
          action={
            <Button variant="accent" onClick={() => setAddOpen(true)}>
              Add your first job post
            </Button>
          }
        >
          Save a job post, track its status from interested to offer, and tailor your resume
          against it in one place.
        </EmptyState>
      ) : (
        <>
          <div className="toolbar">
            <div className="search">
              <span className="search-glyph" aria-hidden="true">
                <Icon name="search" />
              </span>
              <input
                ref={searchRef}
                type="search"
                value={search}
                onChange={(e) => onQueryChange({ q: e.target.value || undefined })}
                placeholder="Search role, company, notes…"
                aria-label="Search applications"
              />
            </div>
            <div className="sort-control">
              <label htmlFor="application-sort">Sort by</label>
              <select
                id="application-sort"
                value={sortChoice}
                onChange={(e) => {
                  const choice = parseSortChoice(e.target.value)
                  if (choice) {
                    onQueryChange({ sort: choice.field, dir: choice.direction })
                  }
                }}
              >
                {SORT_CHOICES.map((choice) => {
                  const value = `${choice.field}:${choice.direction}`
                  return (
                    <option key={value} value={value}>
                      {choice.label}
                    </option>
                  )
                })}
              </select>
            </div>
            <div className="filter-chips" role="group" aria-label="Filter by status">
              <button
                type="button"
                className="chip-btn"
                aria-pressed={filter === 'all'}
                onClick={() => onQueryChange({ status: undefined })}
              >
                All <span className="chip-count">{counts.all}</span>
              </button>
              <button
                type="button"
                className="chip-btn"
                aria-pressed={filter === 'followup'}
                onClick={() => onQueryChange({ status: 'followup' })}
                title="Active applications with no recruiter contact for 7+ days"
              >
                Follow up <span className="chip-count">{counts.followup ?? 0}</span>
              </button>
              {STATUSES.map((s) => (
                <button
                  key={s}
                  type="button"
                  className="chip-btn"
                  aria-pressed={filter === s}
                  onClick={() => onQueryChange({ status: s })}
                >
                  {STATUS_LABELS[s]} <span className="chip-count">{counts[s]}</span>
                </button>
              ))}
            </div>
          </div>

          {shown.length > 0 && (
            <BulkDeleteToolbar
              items={shown}
              selectedIds={selectedIds}
              onSelectionChange={setSelectedIds}
              onDelete={openBulkDelete}
              noun="application"
              busy={deleteBusy && bulkDeleting !== null}
              disabled={actionsLocked}
            />
          )}

          {shown.length === 0 ? (
            <EmptyState
              icon={filter === 'next' && !debouncedSearch.trim() ? 'briefcase' : 'search'}
              title={
                filter === 'next' && !debouncedSearch.trim()
                  ? 'You’re all caught up'
                  : 'No matching applications'
              }
              action={
                <Button
                  onClick={() => {
                    if (filter === 'next' && debouncedSearch.trim()) {
                      onQueryChange({ q: undefined })
                    } else {
                      onQueryChange({ status: undefined, q: undefined })
                    }
                  }}
                >
                  {filter === 'next'
                    ? debouncedSearch.trim()
                      ? 'Clear search'
                      : 'View all applications'
                    : 'Clear filters'}
                </Button>
              }
            >
              {filter === 'next' && !debouncedSearch.trim()
                ? 'No follow-ups, interview-stage cards, or incomplete cards are waiting.'
                : 'Nothing matches this search and filter combination.'}
            </EmptyState>
          ) : (
            <div className="job-list">
              {shown.map((j) => {
                const tailoring = tailorJobId === j.id
                const result = tailorResultJob === j.id ? tailorResult : null
                const action = nextActionKind(j, today)
                const snoozed = isSnoozed(j, today)
                const followUpDue = isFollowUpDue(j, today)
                return (
                  <article
                    key={j.id}
                    id={`job-${j.id}`}
                    className={`job-card status-${j.status}${snoozed ? ' is-snoozed' : ''}`}
                    aria-labelledby={`job-${j.id}-title`}
                    aria-busy={actionBusyId === j.id}
                  >
                    <div className="job-head">
                      <input
                        type="checkbox"
                        className="bulk-checkbox"
                        checked={selectedIds.has(j.id)}
                        disabled={actionsLocked}
                        onChange={() => toggleJob(j.id)}
                        aria-label={`Select application ${jobHeading(j.title, j.company)}`}
                      />
                      <div className="job-heading">
                        <div className="job-title" id={`job-${j.id}-title`}>
                          {j.title}
                        </div>
                        <div className="job-sub">
                          {j.company && <span>{j.company}</span>}
                          {j.company && j.source && (
                            <span className="sep" aria-hidden="true">
                              ·
                            </span>
                          )}
                          {j.source && <span className="muted">via {j.source}</span>}
                          <StatusPill status={j.status} />
                          {snoozed && (
                            <span className="pill pill-snoozed">
                              Snoozed until {formatDateOnly(j.snoozed_until ?? '')}
                            </span>
                          )}
                          {!snoozed && filter === 'next' && action && (
                            <span className="pill pill-next-action">
                              {NEXT_ACTION_LABELS[action]}
                              {action === 'followup' && j.days_since_contact !== null
                                ? ` · ${j.days_since_contact}d`
                                : ''}
                            </span>
                          )}
                          {!snoozed && filter !== 'next' && followUpDue && (
                            <span className="pill pill-followup" title="No recruiter contact in 7+ days">
                              Follow up · {j.days_since_contact}d
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="job-actions">
                        <label className="sr-only" htmlFor={`status-${j.id}`}>
                          Status for {jobHeading(j.title, j.company)}
                        </label>
                        <select
                          id={`status-${j.id}`}
                          value={j.status}
                          disabled={actionsLocked}
                          onChange={(e) => void changeStatus(j, e.target.value as JobStatus)}
                        >
                          {STATUSES.map((s) => (
                            <option key={s} value={s}>
                              {STATUS_LABELS[s]}
                            </option>
                          ))}
                        </select>
                        {followUpDue && (
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={actionsLocked}
                            onClick={() =>
                              void runJobAction(
                                j.id,
                                { last_contact_at: new Date().toISOString() },
                                'Contact logged today.'
                              )
                            }
                          >
                            Log contact today
                          </Button>
                        )}
                        {(snoozed || filter === 'next' || followUpDue) &&
                          (snoozed ? (
                            <Button
                              size="sm"
                              disabled={actionsLocked}
                              onClick={() =>
                                void runJobAction(
                                  j.id,
                                  { snoozed_until: null },
                                  'Snooze cleared.'
                                )
                              }
                            >
                              Unsnooze
                            </Button>
                          ) : (
                            <Button
                              size="sm"
                              disabled={actionsLocked}
                              onClick={() => {
                                const until = snoozeDateFromNow(7)
                                void runJobAction(
                                  j.id,
                                  { snoozed_until: until },
                                  `Snoozed until ${formatDateOnly(until)}.`
                                )
                              }}
                            >
                              Snooze 7 days
                            </Button>
                          ))}
                        <Button
                          size="sm"
                          variant={tailoring ? 'primary' : 'default'}
                          onClick={() => {
                            setTailorResult(null)
                            setTailorResultJob(null)
                            setTailorError('')
                            setTailorJobId(tailoring ? null : j.id)
                          }}
                          aria-expanded={tailoring}
                        >
                          {tailoring ? 'Close tailor' : 'Tailor resume'}
                        </Button>
                        <Button size="sm" onClick={() => setEditing(j)}>
                          Edit
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          iconOnly
                          aria-label={`Delete ${jobHeading(j.title, j.company)}`}
                          disabled={actionsLocked}
                          onClick={() => setDeleting(j)}
                        >
                          🗑
                        </Button>
                      </div>
                    </div>

                    <div className="job-meta">
                      {j.applied_on && (
                        <>
                          <span>Applied {formatDateOnly(j.applied_on)}</span>
                          <span className="sep" aria-hidden="true">
                            ·
                          </span>
                        </>
                      )}
                      <span title={formatDateTime(lastTouched(j))}>
                        Updated {relativeTime(lastTouched(j))}
                      </span>
                      {j.sent_resume && (
                        <>
                          <span className="sep" aria-hidden="true">
                            ·
                          </span>
                          <span className="sent-resume" title="Resume version sent">
                            📎 {j.sent_resume}
                          </span>
                        </>
                      )}
                      {j.url && (
                        <>
                          <span className="sep" aria-hidden="true">
                            ·
                          </span>
                          <a
                            className="job-link"
                            href={normalizeUrl(j.url)}
                            target="_blank"
                            rel="noreferrer noopener"
                            title={j.url}
                          >
                            {hostnameOf(j.url) || j.url} ↗
                          </a>
                        </>
                      )}
                    </div>

                    {tailoring && (
                      <div className="tailor-panel">
                        {resumes.length === 0 ? (
                          <Alert tone="warn">
                            You need a resume first. Create one on the Resumes tab, then come
                            back to tailor it against this post.
                          </Alert>
                        ) : (
                          <>
                            <div className="tailor-controls">
                              <Field label="Resume" className="">
                                {(p) => (
                                  <select
                                    {...p}
                                    value={tailorResumeId ?? ''}
                                    onChange={(e) => setTailorResumeId(Number(e.target.value))}
                                  >
                                    {resumes.map((r) => (
                                      <option key={r.id} value={r.id}>
                                        {r.name} (v{r.latest_version})
                                      </option>
                                    ))}
                                  </select>
                                )}
                              </Field>
                              <Field
                                label="Instruction"
                                className="field-prompt"
                                hint="Optional. Leave blank to tailor against the job post alone."
                              >
                                {(p) => (
                                  <input
                                    {...p}
                                    value={prompt}
                                    onChange={(e) => setPrompt(e.target.value)}
                                    placeholder="e.g. emphasize backend work…"
                                    maxLength={2000}
                                  />
                                )}
                              </Field>
                              <div className="field tailor-submit">
                                <span className="field-label" aria-hidden="true">
                                  {'\u00A0'}
                                </span>
                                <Button
                                  variant="primary"
                                  loading={tailoringJobId === j.id}
                                  disabled={tailorResumeId == null || tailoringJobId !== null}
                                  onClick={() => void runTailor(j.id)}
                                >
                                  {tailoringJobId === j.id ? 'Tailoring…' : 'Tailor resume'}
                                </Button>
                              </div>
                            </div>

                            <div className="cluster" style={{ gap: '0.35rem' }}>
                              <span className="small muted">Try:</span>
                              {PROMPT_SUGGESTIONS.map((s) => (
                                <button
                                  key={s}
                                  type="button"
                                  className="chip-btn"
                                  onClick={() => setPrompt(s)}
                                >
                                  {s}
                                </button>
                              ))}
                            </div>

                            {tailorError && <Alert tone="error">{tailorError}</Alert>}

                            {result && (
                              <div className="tailor-result">
                                <div className="tailor-summary">
                                  <span>
                                    v{result.base_version} → v{result.version}
                                  </span>
                                  <span>
                                    {formatNumber(result.tokens_in)} in /{' '}
                                    {formatNumber(result.tokens_out)} out
                                  </span>
                                  <span>{formatUsd(result.cost_usd)}</span>
                                </div>
                                {result.notes && <Alert tone="info">{result.notes}</Alert>}
                                {result.warnings.map((w, i) => (
                                  <Alert tone="warn" key={i}>
                                    {w}
                                  </Alert>
                                ))}
                                <DiffView before={result.base_content} after={result.content} />
                                <div className="cluster">
                                  <a
                                    className="btn btn-sm"
                                    href={`/api/resumes/${result.resume_id}/export/pdf?version=${result.version}`}
                                    download
                                  >
                                    Export PDF
                                  </a>
                                  <a
                                    className="btn btn-sm"
                                    href={`/api/resumes/${result.resume_id}/export/docx?version=${result.version}`}
                                    download
                                  >
                                    Export DOCX
                                  </a>
                                  <Button
                                    size="sm"
                                    variant="primary"
                                    onClick={() =>
                                      void markAppliedWith(j, result.version_id, result.version)
                                    }
                                  >
                                    Mark applied with v{result.version}
                                  </Button>
                                  <Button
                                    size="sm"
                                    onClick={() =>
                                      void revertTailored(result.resume_id, result.base_version)
                                    }
                                  >
                                    Revert to v{result.base_version}
                                  </Button>
                                </div>
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    )}

                    <label className="sr-only" htmlFor={`notes-${j.id}`}>
                      Notes for {jobHeading(j.title, j.company)}
                    </label>
                    <textarea
                      id={`notes-${j.id}`}
                      className="job-notes"
                      placeholder="Notes: recruiter name, next step, salary talk…"
                      rows={2}
                      defaultValue={j.notes}
                      onBlur={(e) => {
                        if (e.target.value !== j.notes) {
                          void patch(j.id, { notes: e.target.value }).then((u) => {
                            if (u) toast('Notes saved.', 'success')
                          })
                        }
                      }}
                    />

                    {j.description ? <JobDescription description={j.description} /> : null}

                    {j.status_history.length > 1 && (
                      <ul className="status-history" aria-label="Status history">
                        {j.status_history.map((h, i) => {
                          const allDay = /^\d{4}-\d{2}-\d{2}$/.test(h.at)
                          return (
                            <li key={i} title={allDay ? formatDateOnly(h.at) : formatDateTime(h.at)}>
                              {STATUS_LABELS[h.status as JobStatus] ?? h.status}{' '}
                              <span className="muted">
                                {allDay ? formatDateOnly(h.at) : relativeTime(h.at)}
                              </span>
                            </li>
                          )
                        })}
                      </ul>
                    )}
                  </article>
                )
              })}
            </div>
          )}
        </>
      )}

      {jobs !== null && filter !== 'next' && (
        <ApplicationsRail
          nextCount={nextCounts.next}
          followupCount={nextCounts.followup}
          interviewCount={nextCounts.interview}
          incompleteCount={nextCounts.incomplete}
        />
      )}

      <ConfirmDialog
        open={duplicate !== null}
        title={duplicate?.kind === 'possible' ? 'Possible duplicate' : 'Already tracked'}
        confirmLabel="Open existing"
        secondaryLabel="Save anyway"
        secondaryBusy={adding}
        tone="primary"
        onSecondary={() => void submitJob(true)}
        onCancel={() => {
          setDuplicate(null)
          setFormError('')
        }}
        onConfirm={openExistingDuplicate}
      >
        {duplicate && (
          <>
            <p>
              <strong>{jobHeading(duplicate.title, duplicate.company)}</strong>
            </p>
            <p>
              {duplicate.kind === 'url'
                ? 'The same normalized job link is already in your tracker.'
                : duplicate.kind === 'identity'
                  ? 'The same title and company is already tracked, and one entry has no link.'
                  : 'The same title and company is tracked at a different link. This may be a separate vacancy.'}
            </p>
            <p>
              Open the existing application instead of creating another card, or choose Save
              anyway only for an intentionally separate application.
            </p>
          </>
        )}
        {formError && <Alert tone="error">{formError}</Alert>}
      </ConfirmDialog>

      <ConfirmDialog
        open={deleting !== null}
        title="Delete this application?"
        confirmLabel="Delete"
        busy={deleteBusy}
        onCancel={() => setDeleting(null)}
        onConfirm={confirmDelete}
      >
        <p>
          <strong>{deleting ? jobHeading(deleting.title, deleting.company) : ''}</strong> and its
          notes and status history will be permanently deleted. The resume itself is not
          affected.
        </p>
      </ConfirmDialog>

      <ConfirmDialog
        open={bulkDeleting !== null}
        title={`Delete ${bulkDeleteCount} ${bulkDeleteNoun}?`}
        confirmLabel={`Delete ${bulkDeleteCount} ${bulkDeleteNoun}`}
        cancelLabel="Keep applications"
        busy={deleteBusy}
        onCancel={() => {
          setBulkDeleting(null)
          setBulkDeleteError('')
        }}
        onConfirm={confirmBulkDelete}
      >
        <p>
          <strong>
            {bulkDeleteCount} selected {bulkDeleteNoun}
          </strong>{' '}
          will be permanently deleted, including all notes and status history.
        </p>
        <p className="small muted">
          Resumes are not affected. This cannot be undone.
        </p>
        {bulkDeleteError && <Alert tone="error">{bulkDeleteError}</Alert>}
      </ConfirmDialog>

      <EditJobDialog
        job={editing}
        onCancel={() => setEditing(null)}
        onSave={async (data) => {
          if (!editing) return
          const updated = await patch(editing.id, data)
          if (updated) {
            toast('Application updated.', 'success')
            setEditing(null)
          }
        }}
      />
    </div>
  )
}

function EditJobDialog({
  job,
  onCancel,
  onSave,
}: {
  job: Job | null
  onCancel: () => void
  onSave: (data: Partial<Job>) => Promise<void>
}) {
  const [draft, setDraft] = useState({
    title: '',
    company: '',
    source: '',
    url: '',
    cover_letter: '',
    last_contact: '',
    snoozed_until: '',
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (job) {
      setDraft({
        title: job.title,
        company: job.company,
        source: job.source,
        url: job.url,
        cover_letter: job.cover_letter ?? '',
        last_contact: (job.last_contact_at ?? '').slice(0, 10),
        snoozed_until: job.snoozed_until ?? '',
      })
      setError('')
    }
  }, [job])

  async function submit() {
    if (!draft.title.trim()) {
      setError('A role title is required.')
      return
    }
    setBusy(true)
    try {
      const { last_contact, snoozed_until, ...rest } = draft
      await onSave({
        ...rest,
        url: normalizeUrl(draft.url),
        last_contact_at: last_contact
          ? new Date(`${last_contact}T12:00:00Z`).toISOString()
          : null,
        snoozed_until: snoozed_until || null,
      })
    } finally {
      setBusy(false)
    }
  }

  return (
    <ConfirmDialog
      open={job !== null}
      title="Edit application"
      confirmLabel="Save changes"
      tone="primary"
      busy={busy}
      onCancel={onCancel}
      onConfirm={submit}
    >
      <Field label="Role title" error={error || undefined}>
        {(p) => (
          <input
            {...p}
            value={draft.title}
            onChange={(e) => setDraft({ ...draft, title: e.target.value })}
            maxLength={200}
            autoFocus
          />
        )}
      </Field>
      <Field label="Company">
        {(p) => (
          <input
            {...p}
            value={draft.company}
            onChange={(e) => setDraft({ ...draft, company: e.target.value })}
            maxLength={150}
          />
        )}
      </Field>
      <div className="field-grid">
        <Field label="Source">
          {(p) => (
            <input
              {...p}
              value={draft.source}
              onChange={(e) => setDraft({ ...draft, source: e.target.value })}
              maxLength={80}
            />
          )}
        </Field>
        <Field label="Link">
          {(p) => (
            <input
              {...p}
              value={draft.url}
              onChange={(e) => setDraft({ ...draft, url: e.target.value })}
              maxLength={500}
            />
          )}
        </Field>
      </div>
      <Field
        label="Cover letter sent"
        hint="Stored with this application, so you can answer “what did I send?” for the letter too."
      >
        {(p) => (
          <textarea
            {...p}
            rows={5}
            value={draft.cover_letter}
            onChange={(e) => setDraft({ ...draft, cover_letter: e.target.value })}
            maxLength={20000}
            placeholder="Paste the cover letter you sent for this application…"
          />
        )}
      </Field>
      <div className="field-grid">
        <Field label="Last recruiter contact" hint="Drives the follow-up nudge (7+ days = due).">
          {(p) => (
            <input
              {...p}
              type="date"
              value={draft.last_contact}
              onChange={(e) => setDraft({ ...draft, last_contact: e.target.value })}
            />
          )}
        </Field>
        <div className="field">
          <span className="field-label" aria-hidden="true">&nbsp;</span>
          <Button
            size="sm"
            onClick={() => setDraft({ ...draft, last_contact: new Date().toISOString().slice(0, 10) })}
          >
            Log contact today
          </Button>
        </div>
      </div>
      <Field
        label="Snooze Next Actions until"
        hint="Hidden before this UTC date and eligible again on it. Leave blank to clear the snooze."
      >
        {(p) => (
          <input
            {...p}
            type="date"
            value={draft.snoozed_until}
            onChange={(e) => setDraft({ ...draft, snoozed_until: e.target.value })}
          />
        )}
      </Field>
    </ConfirmDialog>
  )
}
