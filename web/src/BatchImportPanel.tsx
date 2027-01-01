import { useEffect, useMemo, useRef, useState } from 'react'
import { ApiError, api, errorMessage } from './types'
import { formatDateOnly, hostnameOf } from './format'
import { Alert, Button, Field, StatusPill, useToast } from './ui'

const MAX_FILE_BYTES = 1_000_000

type ImportRow = {
  row: number
  title: string
  company: string
  source: string
  url: string
  description: string
  notes: string
  applied_on: string
  errors: string[]
  warnings: string[]
  duplicate: string
  duplicate_kind: 'existing' | 'input' | ''
  duplicate_of: number | null
}

type Preview = {
  preview_hash: string
  rows: ImportRow[]
  row_count: number
  importable_count: number
  duplicate_count: number
  invalid_count: number
}

type CommitResult = {
  created_ids: number[]
  created_count: number
  skipped: { row: number; reason: string }[]
  skipped_count: number
}

export function BatchImportPanel({
  open,
  onOpenChange,
  onImported,
  onBusyChange,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onImported: () => Promise<void>
  onBusyChange?: (busy: boolean) => void
}) {
  const toast = useToast()
  const operationRef = useRef(0)
  const selectAllRef = useRef<HTMLInputElement>(null)
  const [text, setText] = useState('')
  const [source, setSource] = useState('')
  const [fileName, setFileName] = useState('')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [previewPayload, setPreviewPayload] = useState<{ text: string; source: string } | null>(null)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [skipped, setSkipped] = useState<{ row: number; reason: string }[]>([])
  const [previewing, setPreviewing] = useState(false)
  const [readingFile, setReadingFile] = useState(false)
  const [importing, setImporting] = useState(false)
  const [error, setError] = useState('')

  const busy = previewing || readingFile || importing

  // Let the header button reflect real import work without owning the
  // panel's detailed preview state. The parent passes a stable state setter.
  useEffect(() => {
    onBusyChange?.(busy)
  }, [busy, onBusyChange])

  const importableRows = useMemo(
    () => (preview?.rows ?? []).filter((row) => row.errors.length === 0 && !row.duplicate),
    [preview]
  )
  const allSelected =
    importableRows.length > 0 && importableRows.every((row) => selected.has(row.row))
  const partiallySelected = selected.size > 0 && !allSelected

  useEffect(() => {
    if (selectAllRef.current) selectAllRef.current.indeterminate = partiallySelected
  }, [partiallySelected])

  function resetReview() {
    setPreview(null)
    setPreviewPayload(null)
    setSelected(new Set())
    setSkipped([])
    setError('')
  }

  function invalidatePreview() {
    // Invalidate every in-flight read/preview before clearing its result.
    operationRef.current += 1
    setPreviewing(false)
    setReadingFile(false)
    resetReview()
  }

  function updateText(value: string) {
    setText(value)
    invalidatePreview()
  }

  function updateSource(value: string) {
    setSource(value)
    invalidatePreview()
  }

  async function readFile(file: File | undefined) {
    if (!file) return
    const operation = ++operationRef.current
    setPreviewing(false)
    setReadingFile(false)
    setFileName('')
    resetReview()
    if (file.size > MAX_FILE_BYTES) {
      setError('Choose a file smaller than 1 MB, or paste up to 1,000 rows at a time.')
      return
    }
    setReadingFile(true)
    try {
      const contents = await file.text()
      if (operation !== operationRef.current) return
      setText(contents)
      setFileName(file.name)
      const lowerName = file.name.toLowerCase()
      setSource((current) => {
        if (current) return current
        if (lowerName.includes('linkedin')) return 'LinkedIn'
        if (lowerName.includes('indeed')) return 'Indeed'
        return current
      })
    } catch {
      if (operation === operationRef.current) {
        setError('Could not read that file. Choose a CSV, TSV, or plain-text file.')
      }
    } finally {
      if (operation === operationRef.current) setReadingFile(false)
    }
  }

  async function runPreview() {
    if (!text.trim() || busy) return
    const payload = { text, source }
    const operation = ++operationRef.current
    setReadingFile(false)
    resetReview()
    setPreviewing(true)
    try {
      const result = await api<Preview>('/api/jobs/import/preview', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      if (operation !== operationRef.current) return
      setPreview(result)
      setPreviewPayload(payload)
      setSelected(
        new Set(
          result.rows
            .filter((row) => row.errors.length === 0 && !row.duplicate)
            .map((row) => row.row)
        )
      )
    } catch (e) {
      if (operation !== operationRef.current) return
      resetReview()
      setError(errorMessage(e))
    } finally {
      if (operation === operationRef.current) setPreviewing(false)
    }
  }

  function toggleRow(row: ImportRow) {
    if (row.errors.length > 0 || row.duplicate_kind === 'existing') return
    const rows = preview?.rows ?? []
    setSelected((current) => {
      const next = new Set(current)
      if (next.has(row.row)) {
        next.delete(row.row)
        return next
      }
      // Rows duplicated within this file form one choice. Selecting any
      // alternative deselects the previous representative of that group.
      const root = row.duplicate_of ?? row.row
      for (const other of rows) {
        if ((other.duplicate_of ?? other.row) === root) next.delete(other.row)
      }
      next.add(row.row)
      return next
    })
  }

  async function commit() {
    if (selected.size === 0 || !preview || !previewPayload || busy) return
    const payload = previewPayload
    setImporting(true)
    setError('')
    setSkipped([])
    try {
      const result = await api<CommitResult>('/api/jobs/import', {
        method: 'POST',
        body: JSON.stringify({
          ...payload,
          selected_rows: [...selected],
          preview_hash: preview.preview_hash,
        }),
      })
      await onImported()
      setSkipped(result.skipped)
      const message =
        result.created_count === 0
          ? 'No new applications imported.'
          : result.created_count === 1
            ? 'Imported 1 application as Applied.'
            : `Imported ${result.created_count} applications as Applied.`
      toast(
        result.skipped_count > 0 ? `${message} ${result.skipped_count} rows skipped.` : message,
        result.created_count > 0 ? 'success' : 'error'
      )
      if (result.skipped_count === 0) {
        setText('')
        setSource('')
        setFileName('')
        resetReview()
        onOpenChange(false)
      } else {
        // Keep the user's text and show exactly what was skipped. The old
        // preview is cleared so a second click cannot reuse stale row state.
        setPreview(null)
        setPreviewPayload(null)
        setSelected(new Set())
      }
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 504
          ? 'The import request timed out. Check Applications before retrying; some rows may have been saved.'
          : errorMessage(e)
      )
    } finally {
      setImporting(false)
    }
  }

  return (
    <details
      className="card add-panel batch-import"
      open={open}
      onToggle={(e) => onOpenChange(e.currentTarget.open)}
    >
      <summary>
        Import application history
        <Button
          size="sm"
          variant="ghost"
          className="btn-fit add-panel-close"
          onClick={(e) => {
            e.preventDefault()
            e.stopPropagation()
            onOpenChange(false)
          }}
        >
          Close
        </Button>
      </summary>
      <div className="add-form">
        <Alert tone="info">
          Upload or paste data you already have. TrackAJob does not log in to, scrape, or sync
          LinkedIn or Indeed. No applications are saved until you review and confirm the rows.
        </Alert>

        <div className="field-grid">
          <Field
            label="Upload an export"
            hint="CSV, TSV, or TXT, up to 1 MB. Choosing a file fills the text box below."
          >
            {(p) => (
              <input
                {...p}
                type="file"
                accept=".csv,.tsv,.txt,text/csv,text/plain"
                disabled={busy}
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  e.target.value = ''
                  void readFile(file)
                }}
              />
            )}
          </Field>
          <Field label="Default source" hint="Used when a row has no source. URL detection also recognizes LinkedIn and Indeed.">
            {(p) => (
              <input
                {...p}
                value={source}
                onChange={(e) => updateSource(e.target.value)}
                disabled={busy}
                placeholder="LinkedIn, Indeed…"
                maxLength={80}
                list="batch-import-sources"
              />
            )}
          </Field>
        </div>
        <datalist id="batch-import-sources">
          <option value="LinkedIn" />
          <option value="Indeed" />
          <option value="JobStreet" />
          <option value="Referral" />
          <option value="Company site" />
        </datalist>

        <Field
          label="CSV or pasted application rows"
          hint={
            fileName
              ? `${fileName} loaded. Review the text, then preview the import.`
              : 'CSV needs a Title header. Company, URL, Applied Date, Source, Description, and Notes are optional.'
          }
        >
          {(p) => (
            <textarea
              {...p}
              rows={8}
              value={text}
              onChange={(e) => updateText(e.target.value)}
              disabled={busy}
              placeholder={'Title,Company,URL,Applied Date,Source\nBackend Developer,Acme,https://linkedin.com/jobs/view/123,2026-01-15,LinkedIn\n\nOr one per line:\nBackend Developer | Acme | https://linkedin.com/jobs/view/123 | 2026-01-15 | LinkedIn'}
              spellCheck={false}
            />
          )}
        </Field>

        <details className="bookmarklet-box">
          <summary>Where do I get my data?</summary>
          <p>
            For LinkedIn, request <strong>Job applications</strong> from Settings &amp; Privacy →
            Data privacy → Get a copy of your data, then upload the CSV. You can also paste a
            list you already exported.
          </p>
          <p>
            Indeed does not offer a general application-history export. Paste your own list as{' '}
            <code>Title | Company | URL | YYYY-MM-DD | Source</code>. Dates like 01/02/2026 are
            rejected as ambiguous rather than guessed. Spreadsheet date-times such as{' '}
            <code>12/25/26, 9:54 AM</code> are accepted using Excel&apos;s year pivot; quote them
            in CSV. Date-only values still need a four-digit year.
          </p>
          <a
            href="https://www.linkedin.com/help/linkedin/answer/a1339364/downloading-your-account-data"
            target="_blank"
            rel="noreferrer noopener"
          >
            LinkedIn: download your account data ↗
          </a>
        </details>

        {error && <Alert tone="error">{error}</Alert>}
        <div className="sr-only" role="status" aria-live="polite">
          {readingFile
            ? 'Reading file…'
            : previewing
              ? 'Reading import…'
              : preview
                ? `Preview ready. ${preview.importable_count} rows are ready, ${preview.duplicate_count} are duplicates, and ${preview.invalid_count} are invalid.`
                : ''}
        </div>
        {skipped.length > 0 && (
          <Alert tone="warn">
            <span className="batch-skipped">
              <strong>Some rows were not imported. Review the reasons, then preview again.</strong>
              {skipped.map((item) => (
                <span key={item.row}>Row {item.row}: {item.reason}</span>
              ))}
            </span>
          </Alert>
        )}

        <div className="cluster">
          <Button
            variant="primary"
            loading={previewing || readingFile}
            disabled={!text.trim() || busy}
            onClick={() => void runPreview()}
          >
            {previewing || readingFile
              ? 'Reading…'
              : skipped.length > 0
                ? 'Review updated rows'
                : 'Preview import'}
          </Button>
          {preview && (
            <Button disabled={busy} onClick={invalidatePreview}>
              Edit data
            </Button>
          )}
        </div>

        {preview && (
          <section className="batch-review" aria-labelledby="batch-review-title">
            <div className="batch-review-head">
              <div>
                <h2 id="batch-review-title">Review {preview.row_count} rows</h2>
                <p className="small muted">
                  {preview.importable_count} ready · {preview.duplicate_count} duplicates ·{' '}
                  {preview.invalid_count} invalid · {selected.size} selected
                </p>
              </div>
              <StatusPill status="applied" />
            </div>

            <div className="batch-table-wrap">
              <table className="batch-table">
                <caption className="sr-only">
                  Parsed applications. Invalid rows and duplicates of existing applications cannot
                  be selected. For duplicates within this file, choose one row.
                </caption>
                <thead>
                  <tr>
                    <th scope="col">
                      <input
                        ref={selectAllRef}
                        type="checkbox"
                        checked={allSelected}
                        aria-checked={partiallySelected ? 'mixed' : allSelected}
                        disabled={importableRows.length === 0 || busy}
                        onChange={() =>
                          setSelected(
                            allSelected
                              ? new Set()
                              : new Set(importableRows.map((row) => row.row))
                          )
                        }
                        aria-label="Select all importable rows"
                      />
                    </th>
                    <th scope="col">Application</th>
                    <th scope="col">Source</th>
                    <th scope="col">Applied</th>
                    <th scope="col">Review</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((row) => {
                    const disabled = row.errors.length > 0 || row.duplicate_kind === 'existing'
                    return (
                      <tr
                        key={row.row}
                        className={row.errors.length ? 'batch-row-invalid' : row.duplicate ? 'batch-row-duplicate' : ''}
                      >
                        <td>
                          <input
                            type="checkbox"
                            checked={selected.has(row.row)}
                            disabled={disabled || busy}
                            onChange={() => toggleRow(row)}
                            aria-label={`Include row ${row.row}: ${row.title || 'missing title'}`}
                          />
                        </td>
                        <td>
                          <strong>{row.title || 'Missing role title'}</strong>
                          <div className="small muted">{row.company || 'No company supplied'}</div>
                          <div className="small mono">Row {row.row}</div>
                          {row.url && (
                            <a href={row.url} target="_blank" rel="noreferrer noopener" className="small">
                              {hostnameOf(row.url) || row.url} ↗
                            </a>
                          )}
                          {(row.description || row.notes) && (
                            <details className="batch-row-details">
                              <summary>Description and notes</summary>
                              {row.description && <pre>{row.description}</pre>}
                              {row.notes && <p className="small">{row.notes}</p>}
                            </details>
                          )}
                        </td>
                        <td>{row.source || '—'}</td>
                        <td>{row.applied_on ? formatDateOnly(row.applied_on) : 'Import date'}</td>
                        <td>
                          {row.duplicate && <Alert tone="warn">{row.duplicate}</Alert>}
                          {row.errors.map((message) => (
                            <Alert tone="error" key={message}>{message}</Alert>
                          ))}
                          {row.warnings.map((message) => (
                            <Alert tone="warn" key={message}>{message}</Alert>
                          ))}
                          {!disabled && !row.duplicate && row.warnings.length === 0 && (
                            <span className="small muted">Ready</span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <Alert tone="info">
              Selected rows will be created with status <strong>Applied</strong>. Existing
              applications are not changed. For duplicates within this file, selecting one row
              deselects its alternative.
            </Alert>
            <div className="cluster">
              <Button
                variant="primary"
                loading={importing}
                disabled={selected.size === 0 || busy}
                onClick={() => void commit()}
              >
                {importing
                  ? 'Importing…'
                  : `Import ${selected.size} selected ${selected.size === 1 ? 'application' : 'applications'}`}
              </Button>
              <Button
                disabled={busy || selected.size === 0}
                onClick={() => setSelected(new Set())}
              >
                Clear selection
              </Button>
            </div>
          </section>
        )}
      </div>
    </details>
  )
}
