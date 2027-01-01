import { useState } from 'react'
import {
  ENCOURAGEMENT_QUOTES,
  encouragementIndexForDate,
  nextEncouragementIndex,
} from './encouragement'
import { Button } from './ui'

export type ApplicationsRailProps = {
  nextCount: number
  followupCount: number
  interviewCount: number
  incompleteCount: number
}

export function ApplicationsRail({
  nextCount,
  followupCount,
  interviewCount,
  incompleteCount,
}: ApplicationsRailProps) {
  const [quoteIndex, setQuoteIndex] = useState(() => encouragementIndexForDate(new Date()))
  const quote = ENCOURAGEMENT_QUOTES[quoteIndex]
  const actionSummary =
    nextCount === 0
      ? 'You’re all caught up.'
      : `${nextCount} ${nextCount === 1 ? 'action' : 'actions'} waiting.`

  return (
    <aside className="applications-rail" aria-label="Job search helpers">
      <section className="card rail-card" aria-labelledby="next-move-title">
        <h2 className="rail-title" id="next-move-title">
          Your next move
        </h2>
        <p className="rail-summary">{actionSummary}</p>
        <ul className="rail-action-list">
          <li>
            <span>Follow-ups due</span>
            <strong>{followupCount}</strong>
          </li>
          <li>
            <span>Interview stage</span>
            <strong>{interviewCount}</strong>
          </li>
          <li>
            <span>Cards to complete</span>
            <strong>{incompleteCount}</strong>
          </li>
        </ul>
        <a className="rail-link" href="#/next">
          {nextCount === 0 ? 'Open Next Actions' : 'Review next actions'}
          <span aria-hidden="true"> →</span>
        </a>
      </section>

      <section className="card rail-card" aria-labelledby="quick-links-title">
        <h2 className="rail-title" id="quick-links-title">
          Quick links
        </h2>
        <nav className="rail-links" aria-label="Job search shortcuts">
          <a className="rail-link" href="#/resumes">
            Tailor a resume<span aria-hidden="true"> →</span>
          </a>
          <a className="rail-link" href="#/stats">
            View your progress<span aria-hidden="true"> →</span>
          </a>
          <a className="rail-link" href="#/applications?status=followup">
            Review follow-ups<span aria-hidden="true"> →</span>
          </a>
        </nav>
      </section>

      <section className="card rail-card encouragement-card" aria-labelledby="encouragement-title">
        <h2 className="rail-title" id="encouragement-title">
          A little encouragement
        </h2>
        <figure className="encouragement-quote" aria-live="polite">
          <blockquote>“{quote}”</blockquote>
          <figcaption>For your job search, one step at a time.</figcaption>
        </figure>
        <Button
          size="sm"
          variant="ghost"
          className="rail-quote-button"
          aria-label="Show another motivational quote"
          onClick={() => setQuoteIndex((current) => nextEncouragementIndex(current))}
        >
          Another quote
        </Button>
      </section>
    </aside>
  )
}
