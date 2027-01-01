const assert = require('node:assert/strict')
const test = require('node:test')
require('./register-typescript.cjs')

const {
  SORT_CHOICES,
  defaultSortDirection,
  parseSortChoice,
  sortJobs,
} = require('../src/jobSorting.ts')

const jobs = [
  {
    id: 1,
    title: 'beta',
    company: 'Zeta',
    status: 'applied',
    applied_on: '2026-01-02',
    created_at: '2026-01-03T10:00:00',
    updated_at: '2026-01-05T10:00:00',
  },
  {
    id: 2,
    title: 'Alpha',
    company: 'acme',
    status: 'interested',
    applied_on: null,
    created_at: '2026-01-04T10:00:00',
    updated_at: '2026-01-06T10:00:00',
  },
  {
    id: 3,
    title: 'alpha',
    company: 'Beta',
    status: 'offer',
    applied_on: '2025-12-31',
    created_at: '2026-01-02T10:00:00',
    updated_at: '2026-01-04T10:00:00',
  },
  {
    id: 4,
    title: 'Gamma',
    company: '',
    status: 'closed',
    applied_on: '2026-02-01',
    created_at: '2026-01-01T10:00:00',
    updated_at: '2026-01-03T10:00:00',
  },
]

const ids = (items) => items.map((job) => job.id)

test('default sorting is newest updated first and does not mutate input', () => {
  const original = ids(jobs)
  assert.deepEqual(ids(sortJobs(jobs)), [2, 1, 3, 4])
  assert.deepEqual(ids(jobs), original)
})

test('text sorting is case-insensitive, reversible, and stable for ties', () => {
  assert.deepEqual(ids(sortJobs(jobs, 'title')), [2, 3, 1, 4])
  assert.deepEqual(ids(sortJobs(jobs, 'title', 'desc')), [4, 1, 2, 3])
  assert.deepEqual(ids(sortJobs(jobs, 'company', 'asc')), [2, 3, 1, 4])
  assert.deepEqual(ids(sortJobs(jobs, 'company', 'desc')), [1, 3, 2, 4])
})

test('date sorting keeps missing application dates last in both directions', () => {
  assert.deepEqual(ids(sortJobs(jobs, 'applied', 'desc')), [4, 1, 3, 2])
  assert.deepEqual(ids(sortJobs(jobs, 'applied', 'asc')), [3, 1, 4, 2])
  assert.deepEqual(ids(sortJobs(jobs, 'created', 'asc')), [4, 3, 1, 2])
})

test('status sorting follows pipeline order and reverses cleanly', () => {
  assert.deepEqual(ids(sortJobs(jobs, 'status', 'asc')), [2, 1, 3, 4])
  assert.deepEqual(ids(sortJobs(jobs, 'status', 'desc')), [4, 3, 1, 2])
})

test('sort choices are validated and have natural default directions', () => {
  for (const choice of SORT_CHOICES) {
    assert.deepEqual(parseSortChoice(`${choice.field}:${choice.direction}`), {
      field: choice.field,
      direction: choice.direction,
    })
  }
  assert.equal(parseSortChoice('title:sideways'), undefined)
  assert.equal(parseSortChoice('unknown:asc'), undefined)
  assert.equal(parseSortChoice('title:asc:extra'), undefined)
  assert.equal(defaultSortDirection('title'), 'asc')
  assert.equal(defaultSortDirection('applied'), 'desc')
})
