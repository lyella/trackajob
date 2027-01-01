const assert = require('node:assert/strict')
const test = require('node:test')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
require('./register-typescript.cjs')

const { ApplicationsRail } = require('../src/ApplicationsRail.tsx')
const { ENCOURAGEMENT_QUOTES } = require('../src/encouragement.ts')

const renderRail = (props) => renderToStaticMarkup(React.createElement(ApplicationsRail, props))

test('rail renders live action counts, shortcuts, and an encouragement quote', () => {
  const html = renderRail({ nextCount: 4, followupCount: 2, interviewCount: 1, incompleteCount: 1 })
  assert.match(html, /4 actions waiting/)
  assert.match(html, /Follow-ups due/)
  assert.match(html, /Interview stage/)
  assert.match(html, /Cards to complete/)
  assert.match(html, /href="#\/next"/)
  assert.match(html, /href="#\/resumes"/)
  assert.match(html, /href="#\/stats"/)
  assert.match(html, /A little encouragement/)
  assert.match(html, /Show another motivational quote/)
  assert.ok(ENCOURAGEMENT_QUOTES.some((quote) => html.includes(quote)))
})

test('rail has an honest zero-action state', () => {
  const html = renderRail({ nextCount: 0, followupCount: 0, interviewCount: 0, incompleteCount: 0 })
  assert.match(html, /all caught up/)
  assert.match(html, /Open Next Actions/)
  assert.doesNotMatch(html, /actions waiting/)
})
