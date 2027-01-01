const assert = require('node:assert/strict')
const test = require('node:test')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
require('./register-typescript.cjs')

const {
  pruneSelection,
  toggleAllVisible,
  toggleId,
  visibleSelectedIds,
} = require('../src/bulkSelection.ts')
const { BulkDeleteToolbar } = require('../src/BulkDeleteToolbar.tsx')
const { ResumesScreen } = require('../src/ResumesScreen.tsx')

const items = [{ id: 1 }, { id: 2 }, { id: 3 }]
const textOf = (html) =>
  html
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<[^>]*>/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()

const renderToolbar = (selectedIds) =>
  renderToStaticMarkup(
    React.createElement(BulkDeleteToolbar, {
      items,
      selectedIds,
      onSelectionChange: () => {},
      onDelete: () => {},
      noun: 'application',
      busy: false,
    }),
  )

test('visible selection preserves list order and excludes hidden IDs', () => {
  assert.deepEqual(visibleSelectedIds(items, new Set([3, 1, 99])), [1, 3])
  assert.deepEqual(pruneSelection(new Set([1, 99]), items), new Set([1]))
})

test('pruning keeps selection identity when no visible IDs changed', () => {
  const selected = new Set([1, 3])
  assert.strictEqual(pruneSelection(selected, items), selected)
  assert.deepEqual(selected, new Set([1, 3]))
})

test('select all only affects visible items and clears hidden selections', () => {
  assert.deepEqual(toggleAllVisible(items, new Set([1, 2])), new Set([1, 2, 3]))
  assert.deepEqual(toggleAllVisible(items, new Set([1, 2, 3, 99])), new Set())
  assert.deepEqual(toggleAllVisible([{ id: 2 }, { id: 3 }], new Set([1])), new Set([2, 3]))
})

test('individual selection toggles immutably', () => {
  const original = new Set([1])
  const added = toggleId(original, 2)
  assert.deepEqual(added, new Set([1, 2]))
  assert.deepEqual(original, new Set([1]))
  assert.deepEqual(toggleId(added, 1), new Set([2]))
})

test('toolbar renders the exact visible selection count', () => {
  const html = renderToolbar(new Set([1, 3, 99]))
  const text = textOf(html)
  assert.match(html, /aria-label="Bulk application actions"/)
  assert.match(text, /Select all 3 shown/)
  assert.match(text, /2 selected/)
  assert.match(text, /Delete selected \(2\)/)
})

test('toolbar disables deletion when nothing visible is selected', () => {
  const html = renderToolbar(new Set([99]))
  assert.match(textOf(html), /Delete selected/)
  assert.doesNotMatch(textOf(html), /1 selected/)
  assert.match(html, /<button[^>]*disabled=""[^>]*>Delete selected<\/button>/)
})

test('resumes screen wires per-item and select-all checkboxes', () => {
  const html = renderToStaticMarkup(
    React.createElement(ResumesScreen, {
      resumes: [
        { id: 1, name: 'Base', latest_version: 1, versions: [] },
        { id: 2, name: 'Tailored', latest_version: 2, versions: [] },
      ],
      onOpen: () => {},
      onChanged: () => {},
    }),
  )
  assert.match(textOf(html), /Select all 2 shown/)
  assert.match(html, /aria-label="Select resume Base"/)
  assert.match(html, /aria-label="Select resume Tailored"/)
  assert.match(html, /aria-label="Bulk resume actions"/)
})
