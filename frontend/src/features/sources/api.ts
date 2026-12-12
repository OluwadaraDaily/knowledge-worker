import { API_BASE, ApiError } from '../../shared/lib/api'

import type {
  OwnedDocument,
  PickedDocument,
  SelectedFolder,
  SyncRun,
} from './types'

export const RECONNECT_MESSAGE = 'Reconnect Google to manage your sources.'

/** A finished run that left documents searchable, even if some failed. */
export function isIndexed(run: SyncRun | null | undefined) {
  return run?.status === 'completed' || run?.status === 'partially_failed'
}

export function isActive(run: SyncRun | null | undefined) {
  return run?.status === 'pending' || run?.status === 'running'
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API_BASE + path, {
    credentials: 'include',
    ...init,
  })
  if (!response.ok) {
    const message =
      response.status === 401
        ? RECONNECT_MESSAGE
        : response.status === 409
          ? 'A sync is already running.'
          : response.status === 503
            ? 'Syncing is unavailable: the embedding provider is not configured.'
            : 'Something went wrong. Try again.'
    throw new ApiError(response.status, message)
  }
  return (await response.json()) as T
}

export function fetchSelectedFolders() {
  return request<SelectedFolder[]>('/drive/folders/selected')
}

export function fetchPickedDocuments() {
  return request<PickedDocument[]>('/drive/documents/picked')
}

/** Every Doc you own; refresh asks Drive again instead of the server's cache. */
export function fetchOwnedDocuments(refresh: boolean) {
  return request<OwnedDocument[]>(
    '/drive/documents' + (refresh ? '?refresh=true' : ''),
  )
}

/** The latest run, or null before the first sync. */
export async function fetchLatestRun() {
  try {
    return await request<SyncRun>('/drive/sync/runs/latest')
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

export function startSync() {
  return request<SyncRun>('/drive/sync', { method: 'POST' })
}
