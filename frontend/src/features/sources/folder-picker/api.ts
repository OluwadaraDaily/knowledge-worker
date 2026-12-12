import { API_BASE, ApiError } from '../../../shared/lib/api'
import type { PickedDocument, SelectedFolder } from '../types'
import type { FolderNode } from './types'

export const RECONNECT_ERROR = 'Reconnect Google to see your folders.'

export async function fetchFolderTree(refresh: boolean) {
  // The server keeps the folder list for a few minutes; refresh asks Drive again.
  const query = refresh ? '?refresh=true' : ''
  const response = await fetch(API_BASE + '/drive/folders/tree' + query, {
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 401
        ? RECONNECT_ERROR
        : 'Could not load your folders. Try again.',
    )
  }
  return (await response.json()) as FolderNode[]
}

async function put<T>(path: string, body: object, what: string) {
  const response = await fetch(API_BASE + path, {
    method: 'PUT',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 409
        ? `A sync is running. Change ${what} once it finishes.`
        : `Could not save your ${what}. Your selection is kept; try again.`,
    )
  }
  return (await response.json()) as T
}

/** Saves only what changed; each save makes the next sync a full one. */
export async function saveSources({
  folders,
  documents,
}: {
  folders: SelectedFolder[] | null
  documents: PickedDocument[] | null
}) {
  const savedFolders =
    folders &&
    (await put<SelectedFolder[]>(
      '/drive/folders/selected',
      { folders },
      'folders',
    ))
  const savedDocuments =
    documents &&
    (await put<PickedDocument[]>(
      '/drive/documents/picked',
      { documents },
      'Docs',
    ))
  return { savedFolders, savedDocuments }
}
