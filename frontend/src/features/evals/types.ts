export type RunPlan = {
  id: string
  name: string
  chunking_name: string | null
  chunking_method: string
  chunk_size: number | null
  chunk_overlap: number | null
  embedding_model: string
  embedding_dimensions: number
}

export type RunMetrics = {
  questions: number
  hit_at: Record<string, number>
  mrr: number
  not_found: string[]
  failed: Record<string, string>
  /** Absent or null for runs saved before search time was recorded. */
  latency_p50_ms?: number | null
  latency_p95_ms?: number | null
}

export type RunSummary = {
  id: string
  dataset_name: string
  dataset_sha256: string
  plan: RunPlan
  strategy: 'vector' | 'keyword' | 'hybrid' | 'hybrid_rerank'
  top_k: number
  started_at: string
  finished_at: string
  metrics: RunMetrics
}

export type RunQuestion = {
  id: string
  question: string | null
  category: string | null
  expected_file_ids: string[]
  rank: number | null
  error: string | null
  retrieved: { google_file_id: string; chunk_number: number | null }[]
}

export type RunDetail = RunSummary & {
  questions: RunQuestion[]
  document_titles: Record<string, string>
}

export type Dataset = {
  name: string
  questions: number | null
  sha256: string | null
  error: string | null
}

export type Plan = {
  id: string
  name: string
  is_active: boolean
  chunking_name: string
  chunking_method: string
  chunk_size: number | null
  chunk_overlap: number | null
  embedding_model: string
  embedding_dimensions: number
  indexed_documents: number
  total_documents: number
}

export type Job = {
  id: string
  kind: 'evaluation' | 'indexing'
  status: 'running' | 'completed' | 'failed'
  /** The question set being asked, or the plan being indexed. */
  label: string
  /** Questions to ask, or documents to index. */
  total: number
  done: number
  /** Documents that could not be indexed. */
  failed: number
  /** The saved run, or the indexed plan's id. */
  result_id: string | null
  error: string | null
}

export type PlanSpec = {
  method: 'heading_aware' | 'fixed_tokens'
  chunk_size: number
  chunk_overlap: number
  model: string
  dimensions: number
}

export type IndexingEstimate = {
  plan_name: string
  plan_exists: boolean
  documents_total: number
  documents_to_index: number
  chunks: number
  tokens: number
  cost_usd: number
}

export type StartRun = {
  dataset: string
  plan_id: string
  strategy: RunSummary['strategy']
  top_k: number
}
