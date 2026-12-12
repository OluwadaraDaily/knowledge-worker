import { API_BASE, ApiError } from '../../shared/lib/api'

export type SelectedFolder = { id: string; name: string }
export type PickedDocument = { id: string; name: string }

export type OwnedDocument = {
  id: string
  name: string
  modified_at: string | null
  /** Folder names from the top of My Drive down to the Doc's folder. */
  path: string[]
  /** Selections that already include the Doc: its folders, or My Drive. */
  folder_ids: string[]
  in_my_drive: boolean
}

export type SyncFailure = {
  google_file_id: string
  title: string
  web_url: string | null
  stage: 'ingestion' | 'indexing'
  reason: string
}

export type SyncRun = {
  id: string
  status: 'pending' | 'running' | 'completed' | 'partially_failed' | 'failed'
  sync_type?: 'initial' | 'incremental'
  failures?: SyncFailure[]
  documents_discovered: number
  documents_indexed: number
  documents_skipped: number
  documents_failed: number
  // Files in the selected folders that are not Google Docs, so not synced.
  files_unsupported?: number
  started_at: string | null
  completed_at: string | null
  error_message: string | null
}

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
