const assert = require('node:assert/strict')
const test = require('node:test')
require('./register-typescript.cjs')

const { parseHash, routeToHash } = require('../src/router.ts')

test('Next Actions has a real shareable hash route', () => {
  assert.deepEqual(parseHash('#/next'), {
    name: 'applications',
    status: 'next',
    q: undefined,
    job: undefined,
  })
  const hash = routeToHash({ name: 'applications', status: 'next', q: 'engineer' })
  assert.equal(hash, '#/next?q=engineer')
  assert.deepEqual(parseHash(hash), {
    name: 'applications',
    status: 'next',
    q: 'engineer',
    job: undefined,
  })
})

test('leaving Next Actions preserves ordinary application filter URLs', () => {
  assert.equal(
    routeToHash({ name: 'applications', status: 'followup' }),
    '#/applications?status=followup'
  )
  assert.equal(routeToHash({ name: 'applications' }), '#/applications')
})
