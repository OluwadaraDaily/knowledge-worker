import { useQuery } from '@tanstack/react-query'

import { API_BASE, ApiError } from './api'

/** Who is using the app: a Google account, a demo visitor, or nobody yet. */
export type Viewer = { kind: 'google' | 'demo' | 'none'; is_owner: boolean }

export const VIEWER_QUERY_KEY = ['viewer']

// Set when this browser starts the demo, cleared once a Google account signs in. It
// outlives the one-hour demo cookie, so an expired demo can be renewed, not sent to Google.
const DEMO_FLAG = 'knowledge-worker:demo'

async function fetchViewer(): Promise<Viewer> {
  const response = await fetch(API_BASE + '/viewer', {
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiError(response.status, 'Could not reach the workspace.')
  }
  const viewer = (await response.json()) as Viewer
  if (viewer.kind === 'google') forgetDemo()
  return viewer
}

/** Called once a Google account is signed in: its 401s must ask to reconnect. */
export function forgetDemo() {
  localStorage.removeItem(DEMO_FLAG)
}

export function useViewerQuery() {
  return useQuery({
    queryKey: VIEWER_QUERY_KEY,
    queryFn: fetchViewer,
    retry: false,
  })
}

/** Undefined until known; callers keep their full UI meanwhile. */
export function useViewer() {
  return useViewerQuery().data
}

export const DEMO_COOKIES_BLOCKED =
  'The demo needs cookies for this site. Allow them, then reload the page.'

export const DEMO_UNAVAILABLE =
  'The demo isn’t available right now. Connect Google instead, or try again later.'

/** Starts a one-hour demo session on the sample documents. */
export async function startDemoSession(): Promise<void> {
  const response = await fetch(API_BASE + '/demo/session', {
    method: 'POST',
    credentials: 'include',
  })
  if (!response.ok) throw new ApiError(response.status, DEMO_UNAVAILABLE)
  localStorage.setItem(DEMO_FLAG, '1')
}

/**
 * Runs a request; if it fails as signed out and this browser was in the demo, starts a
 * new demo session and runs it once more. A Google user's 401 is passed on unchanged.
 */
export async function renewingDemo<T>(
  request: () => Promise<T>,
  onRenewed: () => void,
): Promise<T> {
  try {
    return await request()
  } catch (error) {
    const expiredDemo =
      error instanceof ApiError &&
      error.status === 401 &&
      localStorage.getItem(DEMO_FLAG) !== null
    if (!expiredDemo) throw error
    await startDemoSession()
    onRenewed()
    try {
      return await request()
    } catch (retryError) {
      // A fresh session refused at once: the browser isn't keeping the demo cookie.
      if (retryError instanceof ApiError && retryError.status === 401) {
        throw new ApiError(0, DEMO_COOKIES_BLOCKED)
      }
      throw retryError
    }
  }
}
