// Original, applicant-focused reminders. No network request or personal data is
// needed, and the wording avoids promising that effort guarantees an offer.
export const ENCOURAGEMENT_QUOTES = [
  'Small steps, repeated with care, can change the direction of your career.',
  'Your experience matters. Let each application show it clearly.',
  'A rejection is information about one opportunity, not a verdict on your worth.',
  'You do not have to feel completely ready to take the next useful step.',
  'One thoughtful application can matter more than ten rushed ones.',
  'Progress counts even when the response has not arrived yet.',
  'Rest is part of the search, not a detour from it.',
  'Keep going gently. Consistency matters more than pressure.',
] as const

const DAY_MS = 86_400_000

/** Select the same quote throughout one UTC calendar day. */
export function encouragementIndexForDate(date: Date): number {
  const utcDay = Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate())
  const dayNumber = Math.floor(utcDay / DAY_MS)
  const count = ENCOURAGEMENT_QUOTES.length
  return ((dayNumber % count) + count) % count
}

export function nextEncouragementIndex(current: number): number {
  return (current + 1) % ENCOURAGEMENT_QUOTES.length
}
