// Mirrors the backend's supported setups (plan_indexing.EMBEDDING_MODELS).
export const MODELS: Record<string, number[]> = {
  'text-embedding-3-small': [512, 1536],
  'text-embedding-3-large': [256, 1024, 3072],
}

export const number = new Intl.NumberFormat()

export function cost(usd: number) {
  return usd < 0.01 ? 'under $0.01' : `about $${usd.toFixed(2)}`
}
