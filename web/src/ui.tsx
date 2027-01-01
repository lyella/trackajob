import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
} from 'react'

/* ---------------- Button ---------------- */

type Variant = 'default' | 'primary' | 'accent' | 'danger' | 'danger-solid' | 'ghost'

export function Button({
  variant = 'default',
  size,
  loading = false,
  block = false,
  iconOnly = false,
  className = '',
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant
  size?: 'sm'
  loading?: boolean
  block?: boolean
  iconOnly?: boolean
}) {
  const classes = [
    'btn',
    variant !== 'default' ? `btn-${variant}` : '',
    size === 'sm' ? 'btn-sm' : '',
    block ? 'btn-block' : '',
    iconOnly ? 'btn-icon' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ')
  return (
    <button
      type="button"
      {...rest}
      className={classes}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
    >
      {loading && <span className="spinner" aria-hidden="true" />}
      {children}
    </button>
  )
}

/* ---------------- Field ---------------- */

export function Field({
  label,
  hint,
  error,
  children,
  id,
  className = '',
  hideLabel = false,
}: {
  label: string
  hint?: ReactNode
  error?: string
  children: (props: {
    id: string
    'aria-describedby': string | undefined
    'aria-invalid': boolean | undefined
  }) => ReactNode
  id?: string
  className?: string
  hideLabel?: boolean
}) {
  const autoId = useId()
  const fieldId = id ?? autoId
  const hintId = hint ? `${fieldId}-hint` : undefined
  const errorId = error ? `${fieldId}-error` : undefined
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined

  return (
    <div className={`field ${className}`}>
      <label className={hideLabel ? 'sr-only' : 'field-label'} htmlFor={fieldId}>
        {label}
      </label>
      {children({
        id: fieldId,
        'aria-describedby': describedBy,
        'aria-invalid': error ? true : undefined,
      })}
      {hint && !error && (
        <span className="field-hint" id={hintId}>
          {hint}
        </span>
      )}
      {error && (
        <span className="field-error" id={errorId}>
          {error}
        </span>
      )}
    </div>
  )
}

/* ---------------- Toasts ---------------- */

export type ToastTone = 'success' | 'error' | 'info'
type Toast = { id: number; message: string; tone: ToastTone }

const ToastContext = createContext<(message: string, tone?: ToastTone) => void>(
  () => {}
)

export function useToast() {
  return useContext(ToastContext)
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const nextId = useRef(1)

  const dismiss = useCallback((id: number) => {
    setToasts((t) => t.filter((x) => x.id !== id))
  }, [])

  const push = useCallback(
    (message: string, tone: ToastTone = 'info') => {
      const id = nextId.current++
      setToasts((t) => [...t.slice(-2), { id, message, tone }])
      window.setTimeout(() => dismiss(id), tone === 'error' ? 7000 : 4000)
    },
    [dismiss]
  )

  return (
    <ToastContext.Provider value={push}>
      {children}
      {/* Polite, not assertive: a saved note should not interrupt a screen
          reader mid-sentence. Errors still announce because they are new nodes. */}
      <div className="toast-region" role="status" aria-live="polite" aria-atomic="false">
        {toasts.map((t) => (
          <div key={t.id} className="toast" data-tone={t.tone}>
            <span className="toast-message">{t.message}</span>
            <button
              type="button"
              className="btn btn-ghost btn-icon"
              aria-label="Dismiss notification"
              onClick={() => dismiss(t.id)}
            >
              ×
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

/* ---------------- Confirm dialog ---------------- */

export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  cancelLabel = 'Cancel',
  secondaryLabel,
  onSecondary,
  secondaryBusy = false,
  tone = 'danger',
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean
  title: string
  children?: ReactNode
  confirmLabel: string
  cancelLabel?: string
  secondaryLabel?: string
  onSecondary?: () => void
  secondaryBusy?: boolean
  tone?: 'danger' | 'primary'
  busy?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const locked = busy || secondaryBusy

  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (open && !el.open) el.showModal()
    if (!open && el.open) el.close()
  }, [open])

  // Escape and backdrop clicks both cancel; the native dialog handles Escape,
  // this handles the backdrop.
  return (
    <dialog
      ref={ref}
      className="confirm"
      onCancel={(e) => {
        e.preventDefault()
        if (!locked) onCancel()
      }}
      onClick={(e) => {
        if (e.target === ref.current && !locked) onCancel()
      }}
      aria-labelledby="confirm-title"
    >
      <h2 id="confirm-title">{title}</h2>
      <div className="stack">{children}</div>
      <div className="dialog-actions">
        <Button onClick={onCancel} disabled={locked}>
          {cancelLabel}
        </Button>
        {secondaryLabel && onSecondary && (
          <Button onClick={onSecondary} loading={secondaryBusy} disabled={busy}>
            {secondaryLabel}
          </Button>
        )}
        <Button
          variant={tone === 'danger' ? 'danger-solid' : 'primary'}
          onClick={onConfirm}
          loading={busy}
          disabled={secondaryBusy}
          autoFocus
        >
          {confirmLabel}
        </Button>
      </div>
    </dialog>
  )
}

/* ---------------- Icons ---------------- */

/* Hand-set inline SVGs, stroke style: no emoji, no icon font. */

export type IconName = 'briefcase' | 'doc' | 'search' | 'chart' | 'sun' | 'moon' | 'knot' | 'clock'

const ICON_PATHS: Record<IconName, ReactNode> = {
  briefcase: (
    <>
      <rect x="3" y="7.5" width="18" height="12" rx="1.5" />
      <path d="M9 7.5V6a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v1.5" />
      <path d="M3 12.5h18" />
    </>
  ),
  doc: (
    <>
      <path d="M6 3h8l4 4v14H6z" />
      <path d="M14 3v4h4" />
      <path d="M9 12h6M9 15.5h6M9 8.5h2" />
    </>
  ),
  search: (
    <>
      <circle cx="10.5" cy="10.5" r="6.5" />
      <path d="M15.5 15.5 21 21" />
    </>
  ),
  chart: (
    <>
      <path d="M4 4v16h16" />
      <path d="M8 16v-5M12.5 16V8M17 16v-3" />
    </>
  ),
  sun: (
    <>
      <circle cx="12" cy="12" r="4.2" />
      <path d="M12 2.5v2.4M12 19.1v2.4M2.5 12h2.4M19.1 12h2.4M5 5l1.7 1.7M17.3 17.3 19 19M19 5l-1.7 1.7M6.7 17.3 5 19" />
    </>
  ),
  moon: (
    <>
      <path d="M20 13.5A8 8 0 0 1 10.5 4 7.5 7.5 0 1 0 20 13.5z" />
    </>
  ),
  /* The brand knot: a lemniscate, drawn as one stroke. */
  knot: (
    <>
      <path d="M7 12c0-2 1.6-3.6 3.6-3.6 2.9 0 4.9 7.2 7.8 7.2 2 0 3.6-1.6 3.6-3.6s-1.6-3.6-3.6-3.6c-2.9 0-4.9 7.2-7.8 7.2C8.6 15.6 7 14 7 12z" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
}

export function Icon({
  name,
  className,
}: {
  name: IconName
  className?: string
}) {
  return (
    <svg
      className={className}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={name === 'knot' ? 2.4 : 1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {ICON_PATHS[name]}
    </svg>
  )
}

/* ---------------- Empty state ---------------- */

export function EmptyState({
  icon,
  title,
  children,
  action,
}: {
  icon: IconName
  title: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="empty-state">
      <span className="empty-glyph" aria-hidden="true">
        <Icon name={icon} />
      </span>
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

/* ---------------- Alert ---------------- */

export function Alert({
  tone = 'info',
  children,
}: {
  tone?: 'info' | 'error' | 'warn' | 'success'
  children: ReactNode
}) {
  return (
    <div className={`alert alert-${tone}`} role={tone === 'error' ? 'alert' : undefined}>
      <span>{children}</span>
    </div>
  )
}

/* ---------------- Wide tables ---------------- */

export function TableScroll({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="table-scroll" role="region" aria-label={label} tabIndex={0}>
      {children}
    </div>
  )
}

/* ---------------- Status pill ---------------- */

export const STATUSES = [
  'interested',
  'applied',
  'interview',
  'offer',
  'rejected',
  'closed',
] as const
export type JobStatus = (typeof STATUSES)[number]

export const STATUS_LABELS: Record<JobStatus, string> = {
  interested: 'Interested',
  applied: 'Applied',
  interview: 'Interview',
  offer: 'Offer',
  rejected: 'Rejected',
  closed: 'Closed',
}

export function StatusPill({ status }: { status: JobStatus }) {
  return (
    <span className={`pill pill-${status}`}>{STATUS_LABELS[status] ?? status}</span>
  )
}

/* ---------------- Loading ---------------- */

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="loading-page">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}

/* ---------------- Hooks ---------------- */

/** Debounces a value; used for search so typing does not refilter per keystroke. */
export function useDebounced<T>(value: T, ms = 150): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms)
    return () => window.clearTimeout(t)
  }, [value, ms])
  return v
}

export function useStableCallback<T extends (...args: never[]) => unknown>(fn: T): T {
  const ref = useRef(fn)
  useEffect(() => {
    ref.current = fn
  })
  return useMemo(() => ((...args: never[]) => ref.current(...args)) as T, [])
}
