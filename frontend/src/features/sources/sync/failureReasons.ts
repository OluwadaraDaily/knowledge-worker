/** Plain-language explanations for the backend's failure reason codes. */
const REASONS: Record<string, string> = {
  authentication: 'Google access expired. Reconnect in Settings.',
  rate_limit: 'Google is limiting requests. Sync again in a few minutes.',
  transient: 'Google had a temporary problem. Sync again.',
  upstream: 'Google could not return this document. Sync again.',
  malformed: 'Google returned this document in a form the app could not read.',
  processing: 'The document content could not be read.',
  embedding_authentication:
    'The indexing service rejected its API key. Check the server configuration.',
  embedding_quota:
    'The OpenAI account has no remaining credit. Add credit or raise the spending limit, then sync again.',
  embedding_rate_limit:
    'The indexing service is limiting requests. Sync again later.',
  embedding_transient:
    'The indexing service had a temporary problem. Sync again.',
  embedding_upstream:
    'The indexing service could not process this document. Sync again.',
  embedding_malformed:
    'The indexing service returned an unexpected response. Sync again.',
}

export function describeFailure(reason: string) {
  return REASONS[reason] ?? 'Unexpected error. The server log has details.'
}
