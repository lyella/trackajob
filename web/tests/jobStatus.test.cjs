const assert = require('node:assert/strict')
const test = require('node:test')
require('./register-typescript.cjs')

const { updateJobStatus } = require('../src/jobStatus.ts')

const job = { id: 7, status: 'applied', notes: 'Keep this edit' }

function handlers(events) {
  return {
    onPendingChange: (id) => events.push(['pending', id]),
    onOptimistic: (changed) => events.push(['optimistic', changed.status, changed.notes]),
    onSuccess: (changed) => events.push(['success', changed.status, changed.notes]),
    onRollback: (previous) => events.push(['rollback', previous.status, previous.notes]),
  }
}

test('status renders before a deferred request resolves, then uses the server job', async () => {
  let resolveRequest
  const request = new Promise((resolve) => {
    resolveRequest = resolve
  })
  const events = []
  const pending = updateJobStatus(job, 'interview', false, () => request, handlers(events))

  assert.deepEqual(events, [
    ['pending', 7],
    ['optimistic', 'interview', 'Keep this edit'],
  ])

  resolveRequest({ ...job, status: 'interview', notes: 'Server response' })
  const result = await pending
  assert.equal(result.ok, true)
  assert.equal(result.job.notes, 'Server response')
  assert.deepEqual(events.slice(2), [
    ['success', 'interview', 'Server response'],
    ['pending', null],
  ])
  assert.equal(job.status, 'applied')
})

test('a failed request restores the previous status and clears pending state', async () => {
  const events = []
  const result = await updateJobStatus(
    job,
    'offer',
    false,
    () => Promise.reject(new Error('Network unavailable')),
    handlers(events),
  )

  assert.equal(result.ok, false)
  assert.match(result.error.message, /Network unavailable/)
  assert.deepEqual(events, [
    ['pending', 7],
    ['optimistic', 'offer', 'Keep this edit'],
    ['rollback', 'applied', 'Keep this edit'],
    ['pending', null],
  ])
})

test('concurrent and unchanged status updates do not start a request', async () => {
  for (const [current, next, busy] of [
    [job, 'interview', true],
    [job, 'applied', false],
  ]) {
    const events = []
    let saves = 0
    const result = await updateJobStatus(
      current,
      next,
      busy,
      () => {
        saves += 1
        return Promise.resolve(current)
      },
      handlers(events),
    )
    assert.equal(result, null)
    assert.equal(saves, 0)
    assert.deepEqual(events, [])
  }
})
