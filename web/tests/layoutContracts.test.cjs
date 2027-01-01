// Source-level layout contracts; Windows browser tools cannot capture computed styles.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const test = require('node:test')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
require('./register-typescript.cjs')

const { TableScroll } = require('../src/ui.tsx')
const css = fs.readFileSync(path.join(__dirname, '../src/styles.css'), 'utf8')

test('wide tables have a labelled keyboard-scrollable region', () => {
  const html = renderToStaticMarkup(
    React.createElement(
      TableScroll,
      { label: 'Resume version statistics' },
      React.createElement('table', null, React.createElement('tbody')),
    ),
  )
  assert.match(html, /class="table-scroll"/)
  assert.match(html, /role="region"/)
  assert.match(html, /aria-label="Resume version statistics"/)
  assert.match(html, /tabindex="0"/)
  assert.match(html, /<table><tbody><\/tbody><\/table>/)
  assert.match(css, /\.table-scroll\s*\{[^}]*max-width:\s*100%;[^}]*overflow-x:\s*auto;/s)
  assert.match(css, /\.version-table\s*\{[^}]*min-width:\s*42rem;/s)
})

test('search, sort, and filters have explicit desktop and mobile alignment', () => {
  assert.match(css, /\.sort-control\s*\{[^}]*display:\s*flex;[^}]*align-items:\s*center;/s)
  assert.match(css, /\.sort-control select\s*\{[^}]*width:\s*auto;[^}]*min-width:\s*11rem;/s)
  assert.match(css, /\.toolbar \.filter-chips\s*\{[^}]*flex:\s*1 1 100%;/s)

  const mobile = css.split('@media (max-width: 40rem)')[1]
  assert.ok(mobile, 'mobile breakpoint should exist')
  assert.match(mobile, /\.sort-control select\s*\{[^}]*flex:\s*1 1 auto;[^}]*min-width:\s*0;/s)
  assert.match(mobile, /\.row-fields > \*\s*\{[^}]*flex:\s*1 1 100%;/s)
  assert.match(mobile, /\.field-grid, \.field-grid-narrow\s*\{[^}]*grid-template-columns:\s*minmax\(0, 1fr\);/s)
  assert.match(mobile, /\.dialog-actions \.btn\s*\{[^}]*flex:\s*1 1 8rem;/s)
})

test('long lists skip offscreen layout but print every card', () => {
  assert.match(
    css,
    /\.job-card,\s*\.resume-card\s*\{[^}]*content-visibility:\s*auto;[^}]*contain-intrinsic-size:\s*20rem;[^}]*contain-intrinsic-size:\s*auto 20rem;/s,
  )
  const print = css.split('@media print')[1]
  assert.ok(print, 'print breakpoint should exist')
  assert.match(
    print,
    /\.job-card,\s*\.resume-card\s*\{[^}]*content-visibility:\s*visible;[^}]*contain-intrinsic-size:\s*none;/s,
  )
})

test('long content and action rows wrap instead of overflowing', () => {
  assert.match(css, /\.job-desc pre\s*\{[^}]*white-space:\s*pre-wrap;[^}]*overflow-wrap:\s*anywhere;/s)
  assert.match(css, /\.resume-card-actions\s*\{[^}]*flex-wrap:\s*wrap;/s)
  assert.match(css, /\.editor-bar-actions\s*\{[^}]*flex-wrap:\s*wrap;/s)
  assert.match(css, /\.chart-companies li > span:first-child\s*\{[^}]*min-width:\s*0;[^}]*overflow-wrap:\s*anywhere;/s)
  assert.match(css, /\.alert\s*\{[^}]*overflow-wrap:\s*anywhere;/s)
  assert.match(css, /\.auth-tagline, \.auth-footer, \.dev-link-body\s*\{[^}]*overflow-wrap:\s*anywhere;/s)
  assert.match(css, /\.dialog-actions\s*\{[^}]*flex-wrap:\s*wrap;/s)
})
