const assert = require('node:assert/strict')
const test = require('node:test')
require('./register-typescript.cjs')

const {
  isFollowUpDue,
  isSnoozed,
  nextActionKind,
  snoozeDateFromNow,
  utcDateInputValue,
} = require('../src/nextActions.ts')

const job = (overrides = {}) => ({
  status: 'applied',
  company: 'Acme',
  url: 'https://example.com/job',
  follow_up_due: false,
  snoozed_until: null,
  ...overrides,
})

test('UTC snooze dates cross month boundaries correctly', () => {
  const from = new Date('2026-01-29T23:30:00Z')
  assert.equal(utcDateInputValue(from), '2026-01-29')
  assert.equal(snoozeDateFromNow(7, from), '2026-02-05')
})

test('a snooze expires on the selected date', () => {
  assert.equal(isSnoozed(job({ snoozed_until: '2026-01-16' }), '2026-01-15'), true)
  assert.equal(isSnoozed(job({ snoozed_until: '2026-01-16' }), '2026-01-16'), false)
  assert.equal(isSnoozed(job(), '2026-01-15'), false)
})

test('next action queues are prioritized and exclude finished cards', () => {
  assert.equal(nextActionKind(job({ follow_up_due: true }), '2026-01-15'), 'followup')
  assert.equal(nextActionKind(job({ status: 'interview' }), '2026-01-15'), 'interview')
  assert.equal(nextActionKind(job({ company: '' }), '2026-01-15'), 'incomplete')
  assert.equal(nextActionKind(job({ url: '' }), '2026-01-15'), 'incomplete')
  assert.equal(nextActionKind(job({ status: 'rejected', company: '' }), '2026-01-15'), null)
  assert.equal(nextActionKind(job(), '2026-01-15'), null)
})

test('snooze suppresses follow-ups and every next-action queue', () => {
  const snoozed = job({ follow_up_due: true, snoozed_until: '2026-01-20' })
  assert.equal(isFollowUpDue(snoozed, '2026-01-15'), false)
  assert.equal(nextActionKind(snoozed, '2026-01-15'), null)
  assert.equal(isFollowUpDue(snoozed, '2026-01-20'), true)
  assert.equal(nextActionKind(snoozed, '2026-01-20'), 'followup')
})
