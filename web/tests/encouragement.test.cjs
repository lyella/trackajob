const assert = require('node:assert/strict')
const test = require('node:test')
require('./register-typescript.cjs')

const {
  ENCOURAGEMENT_QUOTES,
  encouragementIndexForDate,
  nextEncouragementIndex,
} = require('../src/encouragement.ts')

test('daily encouragement is stable within a UTC day and changes at the boundary', () => {
  assert.equal(encouragementIndexForDate(new Date('2026-01-01T00:00:00Z')), 6)
  assert.equal(encouragementIndexForDate(new Date('2026-01-01T23:59:59Z')), 6)
  assert.equal(encouragementIndexForDate(new Date('2026-01-02T00:00:00Z')), 7)
  // This is already January 2 in UTC, despite the local calendar date.
  assert.equal(encouragementIndexForDate(new Date('2026-01-01T23:30:00-05:00')), 7)
})

test('manual rotation advances and wraps without repeating the collection', () => {
  assert.equal(nextEncouragementIndex(0), 1)
  assert.equal(nextEncouragementIndex(ENCOURAGEMENT_QUOTES.length - 1), 0)
  assert.equal(new Set(ENCOURAGEMENT_QUOTES).size, ENCOURAGEMENT_QUOTES.length)
  assert.ok(ENCOURAGEMENT_QUOTES.length > 1)
  for (const quote of ENCOURAGEMENT_QUOTES) assert.ok(quote.trim().length > 0)
})
