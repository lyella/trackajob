export type SelectableItem = { id: number }

/** Selected IDs in the order the user currently sees them. */
export function visibleSelectedIds(
  items: readonly SelectableItem[],
  selected: ReadonlySet<number>,
): number[] {
  return items.filter((item) => selected.has(item.id)).map((item) => item.id)
}

export function toggleAllVisible(
  items: readonly SelectableItem[],
  selected: ReadonlySet<number>,
): Set<number> {
  const selectedVisible = visibleSelectedIds(items, selected)
  const allSelected = items.length > 0 && selectedVisible.length === items.length
  // Both directions discard hidden IDs so a later delete cannot surprise the user.
  return allSelected ? new Set<number>() : new Set(items.map((item) => item.id))
}

export function toggleId(selected: ReadonlySet<number>, id: number): Set<number> {
  const next = new Set(selected)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  return next
}

/** Hidden selections must not survive a filter or list change. */
export function pruneSelection(
  selected: Set<number>,
  items: readonly SelectableItem[],
): Set<number>
export function pruneSelection(
  selected: ReadonlySet<number>,
  items: readonly SelectableItem[],
): ReadonlySet<number>
export function pruneSelection(
  selected: ReadonlySet<number>,
  items: readonly SelectableItem[],
): ReadonlySet<number> {
  const visible = new Set(items.map((item) => item.id))
  let next: Set<number> | null = null
  for (const id of selected) {
    if (visible.has(id)) continue
    if (next === null) next = new Set(selected)
    next.delete(id)
  }
  // React can skip a no-op state update when the selection is unchanged.
  return next ?? selected
}
