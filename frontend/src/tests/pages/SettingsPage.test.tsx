import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../App'
import { createAppRouter } from '../../router'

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
  render(<App router={createAppRouter()} />)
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
      'http://127.0.0.1:8000/api/v1/auth/google/start?force_reconsent=true',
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
})
