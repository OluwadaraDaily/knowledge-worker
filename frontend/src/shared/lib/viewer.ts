import { useQuery } from '@tanstack/react-query'

import { API_BASE, ApiError } from './api'

/** Who is using the app: a Google account, a demo visitor, or nobody yet. */
export type Viewer = { kind: 'google' | 'demo' | 'none'; is_owner: boolean }

export const VIEWER_QUERY_KEY = ['viewer']

async function fetchViewer(): Promise<Viewer> {
  const response = await fetch(API_BASE + '/viewer', {
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiError(response.status, 'Could not reach the workspace.')
  }
  return (await response.json()) as Viewer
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

export const DEMO_UNAVAILABLE =
  'The demo isn’t available right now. Connect Google instead, or try again later.'

/** Starts a one-hour demo session on the sample documents. */
export async function startDemoSession(): Promise<void> {
  const response = await fetch(API_BASE + '/demo/session', {
    method: 'POST',
    credentials: 'include',
  })
  if (!response.ok) throw new ApiError(response.status, DEMO_UNAVAILABLE)
}
