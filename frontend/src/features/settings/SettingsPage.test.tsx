import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../app/App'
import { createAppRouter } from '../../app/router'

type Reply = { status: number; body?: unknown }

function stubApi(routes: Record<string, Reply>) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url.replace(/^.*\/api\/v1/, '')}`
    const reply = routes[key]
    if (!reply) return Promise.reject(new TypeError(`Unexpected ${key}`))
    return Promise.resolve({
      ok: reply.status < 400,
      status: reply.status,
      json: async () => reply.body,
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const connected = {
  'GET /auth/google/status': {
    status: 200,
    body: { connected: true, email: 'me@example.com' },
  },
}

function renderSettings() {
  window.history.replaceState({}, '', '/settings')
  const router = createAppRouter()
  render(<App router={router} />)
  return router
}

describe('SettingsPage', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the connected account with verified Drive access', async () => {
    stubApi({ ...connected, 'GET /auth/google/verify': { status: 200 } })
    renderSettings()

    expect(await screen.findByText('me@example.com')).toBeVisible()
    expect(
      await screen.findByText('Drive access verified (read-only)'),
    ).toBeVisible()
    expect(screen.getByRole('link', { name: 'Reconnect' })).toHaveAttribute(
      'href',
      'http://127.0.0.1:8000/api/v1/auth/google/start',
    )
  })

  it('asks to reconnect when Drive access was lost', async () => {
    stubApi({ ...connected, 'GET /auth/google/verify': { status: 401 } })
    renderSettings()

    expect(
      await screen.findByText(
        'Drive access was lost. Reconnect to keep syncing.',
      ),
    ).toBeVisible()
  })

  it('disconnects only after confirmation', async () => {
    const fetchMock = stubApi({
      ...connected,
      'GET /auth/google/verify': { status: 200 },
      'DELETE /auth/google': { status: 204 },
    })
    renderSettings()

    fireEvent.click(await screen.findByRole('button', { name: 'Disconnect' }))
    expect(
      fetchMock.mock.calls.some(([, init]) => init?.method === 'DELETE'),
    ).toBe(false)
    expect(
      screen.getByText(/Documents already indexed stay on this device/),
    ).toBeVisible()

    fireEvent.click(screen.getByRole('button', { name: 'Disconnect Google' }))

    expect(
      await screen.findByRole('link', { name: 'Connect Google' }),
    ).toHaveAttribute('href', 'http://127.0.0.1:8000/api/v1/auth/google/start')
  })

  it('keeps the account when disconnecting fails', async () => {
    stubApi({
      ...connected,
      'GET /auth/google/verify': { status: 200 },
      'DELETE /auth/google': { status: 500 },
    })
    renderSettings()

    fireEvent.click(await screen.findByRole('button', { name: 'Disconnect' }))
    fireEvent.click(screen.getByRole('button', { name: 'Disconnect Google' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not disconnect Google. Try again.',
    )
    expect(screen.getByText('me@example.com')).toBeVisible()
  })

  it('reports when the workspace service is unreachable', async () => {
    stubApi({})
    renderSettings()

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not reach the workspace service.',
    )
  })

  it('deletes all data only after typing DELETE, then returns to setup', async () => {
    const fetchMock = stubApi({
      ...connected,
      'GET /auth/google/verify': { status: 200 },
      'DELETE /auth/google/data': { status: 204 },
    })
    const router = renderSettings()

    fireEvent.click(
      await screen.findByRole('button', { name: 'Delete all my data' }),
    )
    const confirm = screen.getByRole('button', { name: 'Delete everything' })
    expect(confirm).toBeDisabled()

    fireEvent.change(screen.getByLabelText(/to confirm/), {
      target: { value: 'delete' },
    })
    expect(confirm).toBeDisabled()
    fireEvent.change(screen.getByLabelText(/to confirm/), {
      target: { value: 'DELETE' },
    })
    fireEvent.click(confirm)

    await waitFor(() => expect(router.state.location.pathname).toBe('/setup'))
    expect(
      fetchMock.mock.calls.filter(([, init]) => init?.method === 'DELETE'),
    ).toHaveLength(1)
  })

  it('explains when deletion is refused during a sync', async () => {
    stubApi({
      ...connected,
      'GET /auth/google/verify': { status: 200 },
      'DELETE /auth/google/data': { status: 409 },
    })
    renderSettings()

    fireEvent.click(
      await screen.findByRole('button', { name: 'Delete all my data' }),
    )
    fireEvent.change(screen.getByLabelText(/to confirm/), {
      target: { value: 'DELETE' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Delete everything' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'A sync is running. Wait for it to finish, then try again.',
    )
  })
})
