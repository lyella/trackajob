import { useEffect, useRef, useState } from 'react'

import { brandIconFor, BRAND_PATHS, type BrandIconKey } from './brandIcons'
import { ResumeContent, ResumeStyle, defaultStyle } from './types'

// Must match app/exporters.py: the preview promises to mirror the download,
// so the separators, date formatting and now the style mapping are kept
// identical to the exporter. The page itself stays a plain white sheet.

const DASH = ' – '

const FONT_CSS: Record<ResumeStyle['font'], string> = {
  sans: 'Arial, Helvetica, sans-serif',
  serif: 'Georgia, "Times New Roman", serif',
  mono: '"Courier New", ui-monospace, monospace',
}

/** Inline SVG brand icon; the PDF draws the same brand as a font glyph. */
function BrandIcon({ name }: { name: BrandIconKey }) {
  const p = BRAND_PATHS[name]
  return (
    <svg className="rt-ico" viewBox={p.vb} aria-hidden="true" focusable="false">
      <path d={p.d} />
    </svg>
  )
}

function Section({ title, children }: { title: string; children?: React.ReactNode }) {
  if (!children) return null
  return (
    <section className="rt-section">
      <h2>{title.toUpperCase()}</h2>
      <hr />
      {children}
    </section>
  )
}

/** A faithful single-column ATS-safe rendering that mirrors the export's
 * style settings: same font family, sizes, spacing, margins and colours,
 * same text-glyph icons. No app chrome around the sheet itself. */

export function ResumePreview({ content }: { content: ResumeContent }) {
  const s = content.style ?? defaultStyle()
  const ptToPx = (pt: number) => `${(pt * 1.3333).toFixed(1)}px`

  const vars = {
    '--rt-font': FONT_CSS[s.font],
    '--rt-base': ptToPx(s.base_size),
    '--rt-name': ptToPx(s.name_size),
    '--rt-head': ptToPx(s.heading_size),
    '--rt-lh': String(s.line_height),
    '--rt-gap': `${Math.round(s.section_gap * 3.5)}px`,
    '--rt-pad': `${Math.round(s.margins_mm * 3.78)}px`,
    '--rt-color': s.color,
    '--rt-accent': s.accent,
  } as React.CSSProperties

  const contactParts = [
    { icon: 'mail' as BrandIconKey, text: content.email },
    { icon: 'phone' as BrandIconKey, text: content.phone },
    { icon: 'pin' as BrandIconKey, text: content.location },
  ].filter((p) => p.text)
  const links = content.links.filter((l) => l.label || l.url)

  // In one-page mode the sheet is an A4 frame; measure whether the content
  // overflows it so the badge can say "fits" vs "export will compact".
  const pageRef = useRef<HTMLElement>(null)
  const [overflows, setOverflows] = useState(false)
  useEffect(() => {
    const el = pageRef.current
    if (!el || !s.one_page) return
    const check = () => setOverflows(el.scrollHeight > el.clientHeight + 2)
    check()
    const ro = new ResizeObserver(check)
    ro.observe(el)
    return () => ro.disconnect()
  }, [s.one_page, content])

  return (
    <>
    <article
      ref={pageRef}
      className={s.one_page ? 'rt-page rt-onepage' : 'rt-page'}
      style={vars}
      aria-label="Resume preview"
    >
      <header>
        <h1>{content.name.trim() || 'Your Name'}</h1>
        {content.title?.trim() ? <p className="rt-title">{content.title}</p> : null}
        {contactParts.length > 0 && (
          <p className="rt-contact">
            {contactParts.map((p, i) => (
              <span key={i}>
                {i > 0 && ' | '}
                {s.icons && <BrandIcon name={p.icon} />}
                {p.text}
              </span>
            ))}
          </p>
        )}
        {links.length > 0 && (
          <p className="rt-contact">
            {links.map((l, i) => {
              const text = l.label && l.url ? `${l.label}: ${l.url}` : l.label || l.url
              return (
                <span key={i}>
                  {i > 0 && ' | '}
                  {s.icons && <BrandIcon name={brandIconFor(l.label, l.url)} />}
                  {text}
                </span>
              )
            })}
          </p>
        )}
      </header>

      <Section title="Summary">
        {content.summary?.trim() ? <p>{content.summary}</p> : undefined}
      </Section>

      <Section title="Skills">
        {content.skills.length > 0 ? <p>{content.skills.join(', ')}</p> : undefined}
      </Section>

      <Section title="Experience">
        {content.experience.length > 0
          ? content.experience.map((e, i) => (
              <div key={i} className="rt-entry">
                <strong>
                  {[e.company, e.role].filter(Boolean).join(DASH) || 'New role'}
                </strong>
                {(e.start || e.end) && (
                  <div className="rt-dates">
                    {e.start || 'Start'}
                    {DASH}
                    {e.end || 'Present'}
                  </div>
                )}
                {e.bullets.filter((b) => b.trim()).length > 0 && (
                  <ul>
                    {e.bullets
                      .filter((b) => b.trim())
                      .map((b, j) => (
                        <li key={j}>{b}</li>
                      ))}
                  </ul>
                )}
              </div>
            ))
          : undefined}
      </Section>

      <Section title="Education">
        {content.education.length > 0
          ? content.education.map((e, i) => (
              <div key={i} className="rt-entry">
                <strong>{[e.school, e.degree].filter(Boolean).join(DASH) || 'New entry'}</strong>
                {e.year ? <div className="rt-dates">({e.year})</div> : null}
              </div>
            ))
          : undefined}
      </Section>

      <Section title="Projects">
        {content.projects.length > 0
          ? content.projects.map((p, i) => (
              <div key={i} className="rt-entry">
                <strong>{p.name || 'New project'}</strong>
                {p.description ? <> — {p.description}</> : null}
                {p.url ? <div className="rt-dates">{p.url}</div> : null}
              </div>
            ))
          : undefined}
      </Section>
    </article>
    {s.one_page && (
      <p className="rt-fit" data-ok={String(!overflows)} role="status">
        {overflows
          ? 'Over one page — export auto-compacts to fit'
          : 'Fits one A4 page'}
      </p>
    )}
  </>
  )
}
