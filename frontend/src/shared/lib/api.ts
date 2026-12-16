export const API_BASE =
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1'

/** A failed request with a message that is safe to show to the user. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const LOOPBACK_HOSTS = ['localhost', '127.0.0.1']

/**
 * In development, the page URL on the API's loopback hostname, or null when it already is.
 * Cookies are per host, so a page on localhost can't use cookies from 127.0.0.1 (or the
 * reverse): the demo session would never come back. Google sign-in already lands on the
 * API's host; this sends every other visit there too.
 */
export function sameHostAsApi(pageUrl: string, apiBase: string): string | null {
  const page = new URL(pageUrl)
  const api = new URL(apiBase)
  if (
    page.hostname === api.hostname ||
    !LOOPBACK_HOSTS.includes(page.hostname) ||
    !LOOPBACK_HOSTS.includes(api.hostname)
  ) {
    return null
  }
  page.hostname = api.hostname
  return page.href
}
