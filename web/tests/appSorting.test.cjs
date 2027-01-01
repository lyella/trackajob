const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const test = require('node:test')
const ts = require('typescript')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
require('./register-typescript.cjs')

const { JobsPanel } = require('../src/JobsPanel.tsx')

function jobsPanelAttributes() {
  const filename = path.join(__dirname, '../src/App.tsx')
  const source = fs.readFileSync(filename, 'utf8')
  const tree = ts.createSourceFile(filename, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  let attributes

  function visit(node) {
    if (ts.isJsxSelfClosingElement(node) && node.tagName.getText(tree) === 'JobsPanel') {
      attributes = new Map(
        node.attributes.properties
          .filter(ts.isJsxAttribute)
          .map((attribute) => [attribute.name.getText(tree), attribute]),
      )
    }
    ts.forEachChild(node, visit)
  }

  visit(tree)
  assert.ok(attributes, 'App.tsx should render JobsPanel')
  return attributes
}

function attributeExpression(attributes, name) {
  const attribute = attributes.get(name)
  assert.ok(attribute, `JobsPanel is missing the ${name} attribute`)
  assert.ok(attribute.initializer && ts.isJsxExpression(attribute.initializer))
  return attribute.initializer.expression.getText()
}

test('App passes the application route sort state to JobsPanel', () => {
  const attributes = jobsPanelAttributes()
  assert.equal(attributeExpression(attributes, 'sort'), 'route.sort')
  assert.equal(attributeExpression(attributes, 'dir'), 'route.dir')
})

const jobs = [
  {
    id: 1,
    title: 'Beta developer',
    company: 'Zeta',
    source: 'LinkedIn',
    url: 'https://example.com/beta',
    description: 'HEAVY_DESCRIPTION_MARKER',
    status: 'applied',
    notes: '',
    status_history: [],
    resume_version_id: null,
    sent_resume: null,
    applied_on: '2026-01-01',
    cover_letter: '',
    last_contact_at: null,
    snoozed_until: null,
    follow_up_due: false,
    days_since_contact: null,
    created_at: '2026-01-01T10:00:00Z',
    updated_at: '2026-01-03T10:00:00Z',
  },
  {
    id: 2,
    title: 'Alpha developer',
    company: 'Acme',
    source: 'Indeed',
    url: 'https://example.com/alpha',
    description: '',
    status: 'applied',
    notes: '',
    status_history: [],
    resume_version_id: null,
    sent_resume: null,
    applied_on: '2026-01-02',
    cover_letter: '',
    last_contact_at: null,
    snoozed_until: null,
    follow_up_due: false,
    days_since_contact: null,
    created_at: '2026-01-02T10:00:00Z',
    updated_at: '2026-01-02T10:00:00Z',
  },
]

function renderPanel(props) {
  // Server rendering does not run the effects that fetch jobs. Seed only the
  // panel's first state slot (jobs); every other hook keeps its real behavior.
  const originalUseState = React.useState
  let seedJobs = true
  React.useState = (initial) => {
    if (seedJobs) {
      seedJobs = false
      return [jobs, () => {}]
    }
    return originalUseState(initial)
  }

  try {
    const html = renderToStaticMarkup(
      React.createElement(JobsPanel, {
        resumes: [],
        pendingImport: null,
        onImportConsumed: () => {},
        statusFilter: 'all',
        search: '',
        onQueryChange: () => {},
        ...props,
      }),
    )
    assert.equal(seedJobs, false, 'the panel should initialize its jobs state')
    return html
  } finally {
    React.useState = originalUseState
  }
}

function renderedJobOrder(html) {
  return [...html.matchAll(/<article[^>]*id="job-(\d+)"/g)].map((match) => Number(match[1]))
}

test('JobsPanel sort props update the selected option and actual card order', () => {
  const defaultHtml = renderPanel({})
  assert.deepEqual(renderedJobOrder(defaultHtml), [1, 2])

  const sortedHtml = renderPanel({ sort: 'title', dir: 'asc' })
  assert.ok(
    sortedHtml.includes('<option value="title:asc" selected="">'),
    'the chosen sort option should be selected',
  )
  assert.deepEqual(renderedJobOrder(sortedHtml), [2, 1])
})

test('closed job descriptions stay out of the list render', () => {
  const html = renderPanel({})
  assert.ok(!html.includes('HEAVY_DESCRIPTION_MARKER'))
  assert.match(html, /<details class="job-desc"><summary>Job description<\/summary><\/details>/)
})

test('selection pruning is tied to filtering rather than sort order', () => {
  const source = fs.readFileSync(path.join(__dirname, '../src/JobsPanel.tsx'), 'utf8')
  const effect = source.match(
    /setSelectedIds\(\(current\) => pruneSelection\(current, (\w+)\)\)\s*\}, \[(\w+)\]\)/,
  )
  assert.ok(effect, 'the selection pruning effect should exist')
  assert.equal(effect[1], 'filtered')
  assert.equal(effect[2], 'filtered')
})
