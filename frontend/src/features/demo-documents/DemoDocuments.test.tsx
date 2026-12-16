import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../app/App'
import { createAppRouter } from '../../app/router'

type Reply = { status: number; body?: unknown }

function stubApi(routes: Record<string, Reply>) {
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      const path = url.replace(/^.*\/api\/v1/, '')
      const reply = routes[path] ?? { status: 404 }
      return Promise.resolve({
        ok: reply.status < 400,
        status: reply.status,
        json: async () => reply.body,
      })
    }),
  )
}

const demo = {
  '/viewer': { status: 200, body: { kind: 'demo', is_owner: false } },
}

function renderAt(path: string) {
  window.history.replaceState({}, '', path)
  render(<App router={createAppRouter()} />)
}

describe('sample documents', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    localStorage.clear()
  })

  it('lists the sample documents with links to read each one', async () => {
    stubApi({
      ...demo,
      '/demo/documents': {
        status: 200,
        body: [
          { slug: '01-company-history', title: 'Company history' },
          { slug: '02-refund-policy', title: 'Refund and returns policy' },
        ],
      },
    })
    renderAt('/demo/documents')

    expect(
      await screen.findByRole('link', { name: 'Refund and returns policy' }),
    ).toHaveAttribute('href', '/demo/documents/02-refund-policy')
  })

  it('shows a document with its headings and lists', async () => {
    stubApi({
      ...demo,
      '/demo/documents/02-refund-policy': {
        status: 200,
        body: {
          slug: '02-refund-policy',
          title: 'Refund and returns policy',
          content:
            '# Refund and returns policy\n\n## Unopened orders\n\nReturn within 30 days.\n\n- Keep the receipt.',
        },
      },
    })
    renderAt('/demo/documents/02-refund-policy')

    expect(
      await screen.findByRole('heading', {
        level: 1,
        name: 'Refund and returns policy',
      }),
    ).toBeVisible()
    expect(
      screen.getByRole('heading', { level: 2, name: 'Unopened orders' }),
    ).toBeVisible()
    expect(screen.getByText('Keep the receipt.').tagName).toBe('LI')
    expect(
      screen.getByRole('link', { name: 'All sample documents' }),
    ).toHaveAttribute('href', '/demo/documents')
  })

  it('tells a signed-in account the documents are part of the demo', async () => {
    stubApi({
      '/viewer': { status: 200, body: { kind: 'google', is_owner: true } },
      '/demo/documents': { status: 403 },
    })
    renderAt('/demo/documents')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The sample documents are part of the demo.',
    )
  })

  it('offers to start the demo when there is no demo session', async () => {
    stubApi({
      '/viewer': { status: 200, body: { kind: 'none', is_owner: false } },
      '/demo/documents': { status: 401 },
    })
    renderAt('/demo/documents')

    expect(
      await screen.findByRole('link', { name: 'Start the demo' }),
    ).toHaveAttribute('href', '/setup')
  })
})
