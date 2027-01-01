import { Button } from './ui'
import { toggleAllVisible, visibleSelectedIds, type SelectableItem } from './bulkSelection'

export function BulkDeleteToolbar({
  items,
  selectedIds,
  onSelectionChange,
  onDelete,
  noun,
  busy,
  disabled = false,
}: {
  items: readonly SelectableItem[]
  selectedIds: ReadonlySet<number>
  onSelectionChange: (selected: Set<number>) => void
  onDelete: (ids: number[]) => void
  noun: 'application' | 'resume'
  busy: boolean
  disabled?: boolean
}) {
  const selectedVisible = visibleSelectedIds(items, selectedIds)
  const allSelected = items.length > 0 && selectedVisible.length === items.length
  const partiallySelected = selectedVisible.length > 0 && !allSelected
  const locked = busy || disabled

  return (
    <div className="bulk-toolbar" role="group" aria-label={`Bulk ${noun} actions`}>
      <label className="bulk-select-all">
        <input
          type="checkbox"
          className="bulk-checkbox"
          checked={allSelected}
          disabled={locked || items.length === 0}
          ref={(input) => {
            if (input) input.indeterminate = partiallySelected
          }}
          onChange={() => onSelectionChange(toggleAllVisible(items, selectedIds))}
        />
        <span>Select all {items.length} shown</span>
      </label>
      {selectedVisible.length > 0 && (
        <span className="bulk-selection-count" role="status">
          {selectedVisible.length} selected
        </span>
      )}
      <Button
        size="sm"
        variant="danger"
        loading={busy}
        disabled={locked || selectedVisible.length === 0}
        onClick={() => onDelete(selectedVisible)}
      >
        Delete selected{selectedVisible.length > 0 ? ` (${selectedVisible.length})` : ''}
      </Button>
    </div>
  )
}
