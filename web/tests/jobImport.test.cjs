const assert = require('node:assert/strict')
const test = require('node:test')
require('./register-typescript.cjs')

const {
  cleanJobImportUrl,
  describeJobImport,
  isIndeedPostApplyUrl,
  jobSource,
} = require('../src/jobImport.ts')

test('Indeed post-apply links prefill Applied and remove visit tracking', () => {
  const url =
    'https://ph.indeed.com/viewjob?from=app-tracker-post_apply-appcard&hl=en&jk=abc123&tk=private-tracking-value'
  const result = describeJobImport(url)

  assert.equal(result.status, 'applied')
  assert.equal(result.source, 'Indeed')
  assert.equal(result.warnings.length, 1)
  assert.equal(
    result.url,
    'https://ph.indeed.com/viewjob?hl=en&jk=abc123'
  )
  assert.equal(isIndeedPostApplyUrl(url), true)
})

test('ordinary job links keep their vacancy parameters and default to Interested', () => {
  const url = 'https://ph.indeed.com/viewjob?jk=abc123&ref=vacancy'
  const result = describeJobImport(url)

  assert.equal(result.status, 'interested')
  assert.equal(result.source, 'Indeed')
  assert.deepEqual(result.warnings, [])
  const cleaned = new URL(result.url)
  assert.equal(cleaned.searchParams.get('jk'), 'abc123')
  assert.equal(cleaned.searchParams.get('ref'), 'vacancy')
  assert.equal(
    isIndeedPostApplyUrl('https://ph.indeed.com/viewjob?jk=abc123&from=notpost_apply'),
    false
  )
})

test('the original URL can supply the post-apply marker after a redirect', () => {
  const result = describeJobImport(
    'https://ph.indeed.com/viewjob?jk=abc123',
    'https://ph.indeed.com/viewjob?jk=abc123&from=post_apply&tk=tracking'
  )
  assert.equal(result.status, 'applied')
})

test('source labels and tracking cleanup do not leak across boards', () => {
  const linkedIn = 'https://ph.linkedin.com/jobs/view/123?from=keep&tk=keep'
  assert.equal(jobSource(linkedIn), 'LinkedIn')
  assert.equal(describeJobImport(linkedIn).status, 'interested')
  assert.equal(cleanJobImportUrl(linkedIn), linkedIn)
  assert.equal(jobSource('https://www.indeed.com/viewjob?jk=abc'), 'Indeed')
})
