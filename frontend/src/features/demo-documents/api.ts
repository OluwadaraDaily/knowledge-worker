import { API_BASE, ApiError } from '../../shared/lib/api'
import type { DemoDocument, DemoDocumentSummary } from './types'

const MESSAGES: Record<number, string> = {
  401: 'Start the demo to read the sample documents.',
  403: 'The sample documents are part of the demo. Your own documents are under Sources.',
  404: 'That sample document was not found.',
}

async function get<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path, { credentials: 'include' })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      MESSAGES[response.status] ?? 'Could not load the sample documents.',
    )
  }
  return (await response.json()) as T
}

export const fetchDemoDocuments = () =>
  get<DemoDocumentSummary[]>('/demo/documents')

export const fetchDemoDocument = (slug: string) =>
  get<DemoDocument>(`/demo/documents/${encodeURIComponent(slug)}`)
