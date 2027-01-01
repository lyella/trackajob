const assert = require('node:assert/strict')
const test = require('node:test')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
require('./register-typescript.cjs')

const { StylePanel } = require('../src/ResumeEditor.tsx')
const { defaultStyle } = require('../src/types.ts')

test('page margin input accepts 1 mm while preserving the default and maximum', () => {
  const style = { ...defaultStyle(), margins_mm: 1 }
  const html = renderToStaticMarkup(
    React.createElement(StylePanel, { style, onChange: () => {} }),
  )
  const label = /<label class="field-label" for="([^"]+)">Page margins \(mm\)<\/label>/.exec(html)
  assert.ok(label, 'page margin label should be rendered')

  const inputStart = html.indexOf(`<input id="${label[1]}"`, label.index)
  const inputEnd = html.indexOf('>', inputStart)
  assert.ok(inputStart >= 0 && inputEnd > inputStart, 'page margin input should be rendered')
  const input = html.slice(inputStart, inputEnd + 1)
  assert.match(input, /type="number"/)
  assert.match(input, /min="1"/)
  assert.match(input, /max="25"/)
  assert.match(input, /step="1"/)
  assert.match(input, /value="1"/)
  assert.equal(defaultStyle().margins_mm, 15)
})
