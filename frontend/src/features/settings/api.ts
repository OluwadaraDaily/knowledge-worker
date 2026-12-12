import { API_BASE, ApiError } from '../../shared/lib/api'

export async function verifyDriveAccess() {
  const response = await fetch(API_BASE + '/auth/google/verify', {
    credentials: 'include',
  })
  return response.ok
}

export async function disconnect() {
  const response = await fetch(API_BASE + '/auth/google', {
    method: 'DELETE',
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiError(response.status, 'Could not disconnect Google.')
  }
}

export async function deleteAllData() {
  const response = await fetch(API_BASE + '/auth/google/data', {
    method: 'DELETE',
    credentials: 'include',
  })
  if (!response.ok) {
    throw new ApiError(
      response.status,
      response.status === 409
        ? 'A sync is running. Wait for it to finish, then try again.'
        : 'Could not delete your data. Nothing was removed; try again.',
    )
  }
}
