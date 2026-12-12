import { API_BASE, ApiError } from '../../shared/lib/api'

export type ConnectionStatus = { connected: boolean; email: string | null }

export const CONNECTION_QUERY_KEY = ['google-connection']

export async function fetchConnection(): Promise<ConnectionStatus> {
  const response = await fetch(API_BASE + '/auth/google/status', {
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiError(response.status, 'Could not reach the workspace.')
  }
  return (await response.json()) as ConnectionStatus
}

export const GOOGLE_START_URL = API_BASE + '/auth/google/start'
