export type StatusUpdateHandlers<T> = {
  onPendingChange: (id: number | null) => void
  onOptimistic: (job: T) => void
  onSuccess: (job: T) => void
  onRollback: (job: T) => void
}

export type StatusUpdateResult<T> =
  | { ok: true; job: T }
  | { ok: false; error: unknown }

/** Render a status immediately, then confirm it or restore only that status. */
export async function updateJobStatus<T extends { id: number; status: string }>(
  job: T,
  nextStatus: T['status'],
  isBusy: boolean,
  save: () => Promise<T>,
  handlers: StatusUpdateHandlers<T>,
): Promise<StatusUpdateResult<T> | null> {
  if (isBusy || job.status === nextStatus) return null

  const optimistic = { ...job, status: nextStatus } as T
  handlers.onPendingChange(job.id)
  try {
    // This callback runs synchronously, before the request can resolve.
    handlers.onOptimistic(optimistic)
    const updated = await save()
    handlers.onSuccess(updated)
    return { ok: true, job: updated }
  } catch (error) {
    handlers.onRollback(job)
    return { ok: false, error }
  } finally {
    handlers.onPendingChange(null)
  }
}
