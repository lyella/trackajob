export type NextActionJob = {
  status: string
  company: string
  url: string
  follow_up_due: boolean
  snoozed_until: string | null
}

export type NextActionKind = 'followup' | 'interview' | 'incomplete'

/** UTC calendar dates match the API and the app's date-only rendering. */
export function utcDateInputValue(date = new Date()): string {
  return date.toISOString().slice(0, 10)
}

export function snoozeDateFromNow(days: number, from = new Date()): string {
  const result = new Date(from.getTime())
  result.setUTCDate(result.getUTCDate() + days)
  return utcDateInputValue(result)
}

/** The selected date itself is eligible again; only later dates are hidden. */
export function isSnoozed(
  job: Pick<NextActionJob, 'snoozed_until'>,
  today = utcDateInputValue()
): boolean {
  return Boolean(job.snoozed_until && job.snoozed_until > today)
}

export function isFollowUpDue(job: NextActionJob, today = utcDateInputValue()): boolean {
  return job.follow_up_due && !isSnoozed(job, today)
}

/** Queues are mutually exclusive, in this priority order. */
export function nextActionKind(
  job: NextActionJob,
  today = utcDateInputValue()
): NextActionKind | null {
  if (isSnoozed(job, today)) return null
  if (job.follow_up_due) return 'followup'
  if (job.status === 'interview') return 'interview'
  if (job.status === 'rejected' || job.status === 'closed') return null
  if (!job.company.trim() || !job.url.trim()) return 'incomplete'
  return null
}
