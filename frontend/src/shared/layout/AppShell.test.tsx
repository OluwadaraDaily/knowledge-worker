import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import App from '../../app/App'
import { createAppRouter } from '../../app/router'

async function renderAt(path: string) {
  window.history.replaceState({}, '', path)
  const router = createAppRouter()
  render(<App router={router} />)
  await router.load()
  return router
}

describe('AppShell', () => {
  beforeAll(() => {
    // jsdom has no <dialog> modal support.
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute('open', '')
    }
    HTMLDialogElement.prototype.close = function () {
      this.removeAttribute('open')
    }
  })

  afterEach(() => {
    document.documentElement.classList.remove('dark')
    localStorage.clear()
    vi.unstubAllGlobals()
  })

  it('marks the current section and navigates between sections', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue({ ok: true, status: 200, json: async () => [] }),
    )
    const router = await renderAt('/ask')

    const rail = screen.getAllByRole('navigation', { name: 'Main' })[0]
    expect(within(rail).getByRole('link', { name: 'Ask' })).toHaveAttribute(
      'data-status',
      'active',
    )

    fireEvent.click(within(rail).getByRole('link', { name: 'Sources' }))

    expect(
      await screen.findByRole('heading', { name: 'Sources' }),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sources')
  })

  it('opens the mobile drawer and closes it after navigating', async () => {
    await renderAt('/ask')
    // Ask also has a (closed) chats panel, so pick the navigation drawer by its label.
    const drawer = document.querySelector<HTMLDialogElement>(
      'dialog[aria-label="Navigation"]',
    )!

    fireEvent.click(screen.getByRole('button', { name: 'Open navigation' }))
    expect(drawer).toHaveAttribute('open')

    fireEvent.click(within(drawer).getByRole('link', { name: 'Settings' }))

    expect(drawer).not.toHaveAttribute('open')
    expect(
      await screen.findByRole('heading', { name: 'Settings' }),
    ).toBeInTheDocument()
  })

  it('toggles the theme from the header', async () => {
    vi.stubGlobal('matchMedia', vi.fn().mockReturnValue({ matches: false }))
    await renderAt('/settings')

    fireEvent.click(
      screen.getByRole('button', { name: 'Switch to dark theme' }),
    )

    expect(document.documentElement).toHaveClass('dark')
    expect(
      screen.getByRole('button', { name: 'Switch to light theme' }),
    ).toBeInTheDocument()
  })
})
