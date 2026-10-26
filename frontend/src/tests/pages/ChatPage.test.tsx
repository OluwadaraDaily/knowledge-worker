import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../App'
import { createAppRouter } from '../../router'

const source = {
  source_id: 'source-1',
  document_id: 'document-1',
  document_title: 'Launch notes / April 18',
  section: 'Launch plan',
  web_url: 'https://docs.google.com/document/d/document-1/edit',
}

function renderChatPage() {
  window.history.replaceState({}, '', '/chat')
  const appRouter = createAppRouter()
  render(<App router={appRouter} />)
  return appRouter.navigate({ to: '/chat' })
}

function response(body: object, ok = true, status = 200) {
  return Promise.resolve({
    ok,
    status,
    json: async () => body,
  })
}

describe('ChatPage', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows an empty workspace and source settings while ready', async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(
          response({ id: 'config-1', name: 'heading-aware / 800' }),
        ),
    )
    await renderChatPage()

    expect(
      await screen.findByText('Your answer will appear here.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Folders' })).toHaveAttribute(
      'href',
      '/folders',
    )
    expect(screen.getByRole('link', { name: 'Connection' })).toHaveAttribute(
      'href',
      '/connect',
    )
    expect(screen.getByRole('button', { name: 'Ask question' })).toBeDisabled()
  })

  it('explains that saved folders still need an initial sync', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response({}, false, 404)))
    await renderChatPage()

    expect(
      await screen.findByText(
        'Your folders are saved, but document processing has not started yet.',
      ),
    ).toBeInTheDocument()
    expect(
      screen.getByText(
        'Selecting folders saves your source scope. The initial sync must run before documents can be searched.',
      ),
    ).toBeInTheDocument()
  })

  it('submits a question and opens grounded source links', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(response({ id: 'config-1', name: 'active index' }))
      .mockResolvedValueOnce(
        response({
          status: 'answered',
          answer: 'The private beta starts two weeks before the launch.',
          strategy: 'hybrid',
          citations: [
            {
              claim: 'The private beta starts two weeks early.',
              source_ids: ['source-1'],
              sources: [source],
            },
          ],
          sources: [source],
        }),
      )
    vi.stubGlobal('fetch', fetchMock)
    await renderChatPage()

    const input = await screen.findByRole('textbox', {
      name: 'Ask your workspace',
    })
    fireEvent.change(input, {
      target: { value: 'When does the private beta start?' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Ask question' }))

    expect(
      await screen.findByText(
        'The private beta starts two weeks before the launch.',
      ),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: /Open Launch notes \/ April 18/ }),
    ).toHaveAttribute('href', source.web_url)
    expect(input).toHaveValue('')
    expect(
      screen.getByText('When does the private beta start?'),
    ).toBeInTheDocument()
    expect(fetchMock).toHaveBeenLastCalledWith(
      'http://127.0.0.1:8000/api/v1/chat',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          question: 'When does the private beta start?',
          processing_plan_id: 'config-1',
          top_k: 8,
        }),
      }),
    )
  })

  it('keeps the question and offers retry after a chat failure', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(response({ id: 'config-1', name: 'active index' }))
      .mockResolvedValueOnce(response({}, false, 503))
      .mockResolvedValueOnce(
        response({
          status: 'insufficient_evidence',
          answer: 'I could not find enough information in your documents.',
          strategy: 'hybrid',
          citations: [],
          sources: [],
        }),
      )
    vi.stubGlobal('fetch', fetchMock)
    await renderChatPage()

    const input = await screen.findByRole('textbox', {
      name: 'Ask your workspace',
    })
    fireEvent.change(input, { target: { value: 'What is missing?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask question' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The workspace could not respond. Try again.',
    )
    expect(input).toHaveValue('What is missing?')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    await waitFor(() =>
      expect(
        screen.getByText('There is not enough evidence yet.'),
      ).toBeInTheDocument(),
    )
    expect(input).toHaveValue('')
  })
})
