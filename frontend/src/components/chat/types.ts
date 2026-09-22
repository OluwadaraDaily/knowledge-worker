export type ChatSource = {
  source_id: string
  document_id: string
  document_title: string
  section: string | null
  web_url: string | null
}

export type ChatCitation = {
  claim: string
  source_ids: string[]
  sources: ChatSource[]
}

export type ChatResponse = {
  status: 'answered' | 'insufficient_evidence'
  answer: string
  strategy: 'metadata' | 'vector' | 'hybrid'
  citations: ChatCitation[]
  sources: ChatSource[]
}
