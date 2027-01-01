export const SORT_FIELDS = [
  'updated',
  'applied',
  'created',
  'title',
  'company',
  'status',
] as const

export type SortField = (typeof SORT_FIELDS)[number]
export type SortDirection = 'asc' | 'desc'

export type SortChoice = {
  field: SortField
  direction: SortDirection
  label: string
}

/** One accessible select can express both the field and its direction. */
export const SORT_CHOICES: readonly SortChoice[] = [
  { field: 'updated', direction: 'desc', label: 'Last updated (newest)' },
  { field: 'updated', direction: 'asc', label: 'Last updated (oldest)' },
  { field: 'applied', direction: 'desc', label: 'Application date (newest)' },
  { field: 'applied', direction: 'asc', label: 'Application date (oldest)' },
  { field: 'created', direction: 'desc', label: 'Date added (newest)' },
  { field: 'created', direction: 'asc', label: 'Date added (oldest)' },
  { field: 'title', direction: 'asc', label: 'Title (A–Z)' },
  { field: 'title', direction: 'desc', label: 'Title (Z–A)' },
  { field: 'company', direction: 'asc', label: 'Company (A–Z)' },
  { field: 'company', direction: 'desc', label: 'Company (Z–A)' },
  { field: 'status', direction: 'asc', label: 'Status (pipeline order)' },
  { field: 'status', direction: 'desc', label: 'Status (reverse order)' },
]

export function isSortField(value: string | null | undefined): value is SortField {
  return Boolean(value && (SORT_FIELDS as readonly string[]).includes(value))
}

export function isSortDirection(
  value: string | null | undefined
): value is SortDirection {
  return value === 'asc' || value === 'desc'
}

export function parseSortField(value: string | null): SortField | undefined {
  return isSortField(value) ? value : undefined
}

export function parseSortDirection(
  value: string | null
): SortDirection | undefined {
  return isSortDirection(value) ? value : undefined
}

export function defaultSortDirection(field: SortField): SortDirection {
  return field === 'title' || field === 'company' || field === 'status'
    ? 'asc'
    : 'desc'
}

export function parseSortChoice(
  value: string
): { field: SortField; direction: SortDirection } | undefined {
  const [field, direction, extra] = value.split(':')
  if (extra !== undefined || !isSortField(field) || !isSortDirection(direction)) {
    return undefined
  }
  return { field, direction }
}

export type SortableJob = {
  id: number
  title: string
  company: string
  status: string
  applied_on: string | null
  created_at: string
  updated_at: string
}

const STATUS_RANK: Record<string, number> = {
  interested: 0,
  applied: 1,
  interview: 2,
  offer: 3,
  rejected: 4,
  closed: 5,
}

function compareIso(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0
}

function compareText(a: string, b: string): number {
  return a.localeCompare(b, undefined, { sensitivity: 'base' })
}

/** Missing values stay last in both directions; known values follow direction. */
function compareOptional(
  a: string | null | undefined,
  b: string | null | undefined,
  direction: SortDirection,
  compare: (a: string, b: string) => number
): number {
  const aMissing = a === null || a === undefined || a.trim() === ''
  const bMissing = b === null || b === undefined || b.trim() === ''
  if (aMissing || bMissing) {
    if (aMissing && bMissing) return 0
    return aMissing ? 1 : -1
  }
  const result = compare((a as string).trim(), (b as string).trim())
  return direction === 'asc' ? result : -result
}

function compareStatus(a: SortableJob, b: SortableJob, direction: SortDirection): number {
  const aStatus = a.status.trim()
  const bStatus = b.status.trim()
  const aRank = STATUS_RANK[aStatus]
  const bRank = STATUS_RANK[bStatus]
  if (aRank === undefined || bRank === undefined) {
    if (aRank === undefined && bRank === undefined) {
      return compareOptional(aStatus, bStatus, direction, compareText)
    }
    return aRank === undefined ? 1 : -1
  }
  if (aRank === bRank) return 0
  return direction === 'asc' ? aRank - bRank : bRank - aRank
}

function compareJobs(
  a: SortableJob,
  b: SortableJob,
  field: SortField,
  direction: SortDirection
): number {
  switch (field) {
    case 'updated':
      return compareOptional(a.updated_at, b.updated_at, direction, compareIso)
    case 'applied':
      return compareOptional(a.applied_on, b.applied_on, direction, compareIso)
    case 'created':
      return compareOptional(a.created_at, b.created_at, direction, compareIso)
    case 'title':
      return compareOptional(a.title, b.title, direction, compareText)
    case 'company':
      return compareOptional(a.company, b.company, direction, compareText)
    case 'status':
      return compareStatus(a, b, direction)
    default:
      return 0
  }
}

/** Return a new array and retain input order for equal values. */
export function sortJobs<T extends SortableJob>(
  jobs: readonly T[],
  field: SortField = 'updated',
  direction?: SortDirection
): T[] {
  if (jobs.length < 2) return [...jobs]
  const resolvedDirection = direction ?? defaultSortDirection(field)
  return jobs
    .map((job, index) => ({ job, index }))
    .sort(
      (a, b) =>
        compareJobs(a.job, b.job, field, resolvedDirection) || a.index - b.index
    )
    .map(({ job }) => job)
}
