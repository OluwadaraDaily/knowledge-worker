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
