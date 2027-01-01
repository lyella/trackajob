import { normalizeUrl } from './format'
import type { JobStatus } from './ui'

export const POST_APPLY_NOTICE =
  'Indeed post-apply link detected. Status is prefilled as Applied; the application date will be the day you save.'

function parseJobUrl(value: string): URL | null {
  const normalized = normalizeUrl(value)
  if (!normalized) return null
  try {
    return new URL(normalized)
  } catch {
    return null
  }
}

function normalizedHost(url: URL): string {
  return url.hostname.toLowerCase().replace(/^www\./, '').replace(/\.$/, '')
}

function isIndeedHost(host: string): boolean {
  return (
    host === 'indeed.com' ||
    host.endsWith('.indeed.com') ||
    host === 'indeed.com.ph' ||
    host.endsWith('.indeed.com.ph')
  )
}

/** Use the board name rather than a country subdomain such as "ph". */
export function jobSource(value: string): string {
  const url = parseJobUrl(value)
  if (!url) return 'paste'
  const host = normalizedHost(url)
  if (host === 'linkedin.com' || host.endsWith('.linkedin.com')) return 'LinkedIn'
  if (isIndeedHost(host)) return 'Indeed'
  return (host.split('.')[0] || 'paste').slice(0, 80)
}

/** Indeed's explicit post-apply attribution is a safe applied-status hint. */
export function isIndeedPostApplyUrl(value: string): boolean {
  const url = parseJobUrl(value)
  if (!url || !isIndeedHost(normalizedHost(url))) return false
  for (const [key, parameter] of url.searchParams) {
    if (
      key.toLowerCase() === 'from' &&
      /(?:^|[-_])post[-_]apply(?:[-_]|$)/i.test(parameter)
    ) {
      return true
    }
  }
  return false
}

/** Remove Indeed visit attribution while preserving vacancy identifiers. */
export function cleanJobImportUrl(value: string): string {
  const normalized = normalizeUrl(value)
  const url = parseJobUrl(normalized)
  if (!url) return normalized
  if (isIndeedHost(normalizedHost(url))) {
    url.searchParams.delete('from')
    url.searchParams.delete('tk')
  }
  return url.toString()
}

export function describeJobImport(
  value: string,
  markerUrl = value
): {
  url: string
  source: string
  status: JobStatus
  warnings: string[]
} {
  const postApply =
    isIndeedPostApplyUrl(value) || (markerUrl !== value && isIndeedPostApplyUrl(markerUrl))
  return {
    url: cleanJobImportUrl(value),
    source: jobSource(value || markerUrl),
    status: postApply ? 'applied' : 'interested',
    warnings: postApply ? [POST_APPLY_NOTICE] : [],
  }
}
