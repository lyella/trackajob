import { useCallback, useEffect, useState } from 'react'
import {
  parseSortDirection,
  parseSortField,
  type SortDirection,
  type SortField,
} from './jobSorting'

export type ApplicationQueryPatch = Partial<{
  status?: string
  q?: string
  job?: number
  sort?: SortField
  dir?: SortDirection
}>

/** A tiny hash router. The app is served as a single page from one Vercel
 * function, so hash routes need no server rewrite rules and keep working on
 * a hard refresh. Every screen is a real URL: Back, Forward, refresh, and
 * "open in new tab" all behave the way people expect. */
export type Route =
  | { name: 'resumes' }
  | { name: 'resume'; id: number }
  | {
      name: 'applications'
      status?: string
      q?: string
      job?: number
      sort?: SortField
      dir?: SortDirection
    }
  | { name: 'stats' }
  | { name: 'login' }
  | { name: 'reset-password'; token: string }
  | { name: 'verify-email'; token: string }

export function parseHash(hash: string): Route {
  const raw = hash.replace(/^#\/?/, '')
  const [pathPart, queryPart] = raw.split('?')
  const segments = pathPart.split('/').filter(Boolean)
  const params = new URLSearchParams(queryPart ?? '')

  if (segments[0] === 'applications' || segments[0] === 'next') {
    const job = Number(params.get('job'))
    const sort = parseSortField(params.get('sort'))
    const dir = sort ? parseSortDirection(params.get('dir')) : undefined
    return {
      name: 'applications',
      status: segments[0] === 'next' ? 'next' : (params.get('status') ?? undefined),
      q: params.get('q') ?? undefined,
      job: Number.isFinite(job) && job > 0 ? job : undefined,
      ...(sort ? { sort } : {}),
      ...(dir ? { dir } : {}),
    }
  }
  if (segments[0] === 'stats') return { name: 'stats' }
  if (segments[0] === 'reset-password')
    return { name: 'reset-password', token: params.get('token') ?? '' }
  if (segments[0] === 'verify-email')
    return { name: 'verify-email', token: params.get('token') ?? '' }
  if (segments[0] === 'resumes' && segments[1]) {
    const id = Number(segments[1])
    if (Number.isFinite(id) && id > 0) return { name: 'resume', id }
  }
  if (segments[0] === 'login') return { name: 'login' }
  return { name: 'resumes' }
}

export function routeToHash(route: Route): string {
  switch (route.name) {
    case 'resume':
      return `#/resumes/${route.id}`
    case 'stats':
      return '#/stats'
    case 'reset-password':
      return `#/reset-password?token=${encodeURIComponent(route.token)}`
    case 'verify-email':
      return `#/verify-email?token=${encodeURIComponent(route.token)}`
    case 'applications': {
      const p = new URLSearchParams()
      const base = route.status === 'next' ? '#/next' : '#/applications'
      if (route.status && route.status !== 'all' && route.status !== 'next') {
        p.set('status', route.status)
      }
      if (route.q) p.set('q', route.q)
      if (route.job) p.set('job', String(route.job))
      if (route.sort) p.set('sort', route.sort)
      if (route.sort && route.dir) p.set('dir', route.dir)
      const qs = p.toString()
      return `${base}${qs ? `?${qs}` : ''}`
    }
    case 'login':
      return '#/login'
    default:
      return '#/resumes'
  }
}

export function useRoute() {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash))

  useEffect(() => {
    const onHash = () => setRoute(parseHash(window.location.hash))
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const navigate = useCallback((next: Route, opts?: { replace?: boolean }) => {
    const hash = routeToHash(next)
    if (window.location.hash === hash) return
    if (opts?.replace) {
      history.replaceState(null, '', hash)
      setRoute(parseHash(hash))
    } else {
      window.location.hash = hash
    }
  }, [])

  /** Updates only the query bits of the applications route, so filters and
   * search survive a refresh and can be shared as a link. */
  const setApplicationQuery = useCallback(
    (patch: ApplicationQueryPatch) => {
      const current = parseHash(window.location.hash)
      const base =
        current.name === 'applications'
          ? current
          : ({ name: 'applications' } as Extract<Route, { name: 'applications' }>)
      const next = { ...base, ...patch }
      if (patch.job === undefined) delete next.job
      if ('sort' in patch) {
        if (patch.sort === undefined) {
          delete next.sort
          delete next.dir
        } else if (!('dir' in patch)) {
          // A new field uses its own natural direction unless one is given.
          delete next.dir
        }
      }
      if ('dir' in patch && patch.dir === undefined) delete next.dir
      const hash = routeToHash(next)
      if (window.location.hash === hash) return
      history.replaceState(null, '', hash)
      setRoute(parseHash(hash))
    },
    []
  )

  return { route, navigate, setApplicationQuery }
}
