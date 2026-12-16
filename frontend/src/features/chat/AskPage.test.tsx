import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import App from '../../app/App'
import { createAppRouter } from '../../app/router'

const source = {
  source_id: 'source-1',
  document_id: 'document-1',
  document_title: 'Launch notes / April 18',
  section: 'Launch plan',
  web_url: 'https://docs.google.com/document/d/document-1/edit',
}

const answered = {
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
}

let viewerKind: 'google' | 'demo' | 'none' = 'google'
let savedChats: object[] = []
const DEMO_FLAG = 'knowledge-worker:demo'

function response(body: object, ok = true, status = 200) {
  return Promise.resolve({ ok, status, json: async () => body })
}

const plan = () => response({ id: 'plan-1', name: 'heading-aware / 800' })

async function renderAskPage(...responses: Promise<unknown>[]) {
  const queue = [...responses]
  // The nav asks who is using the app, and an expired demo starts a new session; every
  // other request takes the next response.
  const fetchMock = vi.fn<(url: string, init?: RequestInit) => unknown>(
    (url) => {
      if (url.endsWith('/viewer'))
        return response({ kind: viewerKind, is_owner: true })
      if (url.endsWith('/demo/session')) return response({}, true, 204)
      if (url.endsWith('/conversations')) return response(savedChats)
      return queue.shift()
    },
  )
  vi.stubGlobal('fetch', fetchMock)
  window.history.replaceState({}, '', '/ask')
  render(<App router={createAppRouter()} />)
  const input = await screen.findByRole('textbox', { name: 'Ask a question' })
  return { fetchMock, input }
}

async function askReady(input: HTMLElement, text: string) {
  await waitFor(() => expect(input).toBeEnabled())
  fireEvent.change(input, { target: { value: text } })
  fireEvent.keyDown(input, { key: 'Enter' })
}

describe('AskPage', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    localStorage.clear()
    viewerKind = 'google'
    savedChats = []
  })

  it('answers with sources, clears the input, and reveals citations on demand', async () => {
    const { fetchMock, input } = await renderAskPage(plan(), response(answered))

    await askReady(input, 'When does the private beta start?')

    expect(
      await screen.findByText(
        'The private beta starts two weeks before the launch.',
      ),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('heading', {
        name: 'When does the private beta start?',
      }),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('link', {
        name: 'Open Launch notes / April 18 in Google Docs',
      }),
    ).toHaveAttribute('href', source.web_url)
    expect(input).toHaveValue('')
    expect(fetchMock).toHaveBeenCalledWith(
      'http://127.0.0.1:8000/api/v1/chat',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          question: 'When does the private beta start?',
          processing_plan_id: 'plan-1',
          top_k: 8,
        }),
      }),
    )

    const toggle = screen.getByRole('button', { name: 'Show citations' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)
    expect(
      screen.getByRole('button', { name: 'Hide citations' }),
    ).toHaveAttribute('aria-expanded', 'true')
    expect(
      screen.getByText('The private beta starts two weeks early.'),
    ).toBeVisible()
  })

  it('empties and locks the box while answering, then frees it with focus kept', async () => {
    let finish: (value: unknown) => void = () => {}
    const pending = new Promise((resolve) => {
      finish = resolve
    })
    const { input } = await renderAskPage(plan(), pending)
    await waitFor(() => expect(input).toBeEnabled())
    input.focus()

    await askReady(input, 'When does the beta start?')

    expect(
      screen.getByRole('heading', { name: 'When does the beta start?' }),
    ).toBeInTheDocument()
    expect(input).toHaveValue('')
    expect(input).toHaveAttribute('readonly')
    expect(input).toHaveAttribute('placeholder', 'Answering…')

    finish({ ok: true, status: 200, json: async () => answered })

    await waitFor(() => expect(input).not.toHaveAttribute('readonly'))
    expect(input).toHaveValue('')
    expect(input).toHaveFocus()
  })

  it('lets a demo visitor ask a sample question with one click', async () => {
    viewerKind = 'demo'
    const { fetchMock } = await renderAskPage(plan(), response(answered))

    const card = await screen.findByRole('button', {
      name: /What is the house espresso recipe\?/,
    })
    await waitFor(() => expect(card).toBeEnabled())
    fireEvent.click(card)

    expect(
      await screen.findByRole('heading', {
        name: 'What is the house espresso recipe?',
      }),
    ).toBeInTheDocument()
    const chat = fetchMock.mock.calls.find(([url]) => url.endsWith('/chat'))
    expect(JSON.parse(String(chat?.[1]?.body)).question).toBe(
      'What is the house espresso recipe?',
    )
    // Once there is a question, the cards make way for the answer.
    expect(
      screen.queryByRole('heading', { name: 'Try a question' }),
    ).not.toBeInTheDocument()
  })

  it('shows sample questions only in the demo', async () => {
    viewerKind = 'google'
    await renderAskPage(plan())
    await screen.findByRole('textbox', { name: 'Ask a question' })

    expect(
      screen.queryByRole('heading', { name: 'Try a question' }),
    ).not.toBeInTheDocument()
  })

  it('keeps every question and answer in one thread', async () => {
    const scrolled = vi.fn()
    Element.prototype.scrollIntoView = scrolled
    vi.stubGlobal('matchMedia', () => ({ matches: false }))
    const second = {
      ...answered,
      answer: 'Refunds go back to the original card.',
      sources: [
        { ...source, source_id: 'source-2', document_title: 'Refunds' },
      ],
      citations: [],
    }
    const { input } = await renderAskPage(
      plan(),
      response(answered),
      response(second),
    )

    await askReady(input, 'When does the beta start?')
    await screen.findByText(answered.answer)
    await askReady(input, 'Where do refunds go?')
    await screen.findByText(second.answer)

    const first = screen.getByRole('heading', {
      name: 'When does the beta start?',
    })
    const latest = screen.getByRole('heading', { name: 'Where do refunds go?' })
    expect(
      first.compareDocumentPosition(latest) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    expect(screen.getByText(answered.answer)).toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: 'Open Refunds in Google Docs' }),
    ).toBeInTheDocument()
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    // The second question was brought into view; the first needed no scroll.
    expect(scrolled).toHaveBeenCalledTimes(1)
  })

  it('keeps a failed answer on its own turn and retries just that one', async () => {
    Element.prototype.scrollIntoView = vi.fn()
    vi.stubGlobal('matchMedia', () => ({ matches: true }))
    const { input } = await renderAskPage(
      plan(),
      response(answered),
      response({}, false, 503),
      response({ ...answered, answer: 'Second answer, on retry.' }),
    )

    await askReady(input, 'First question?')
    await screen.findByText(answered.answer)
    await askReady(input, 'Second question?')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Something went wrong while answering.',
    )
    expect(screen.getByText(answered.answer)).toBeInTheDocument()
    expect(input).toHaveValue('Second question?')

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(
      await screen.findByText('Second answer, on retry.'),
    ).toBeInTheDocument()
    expect(
      screen.getAllByRole('heading', { name: 'Second question?' }),
    ).toHaveLength(1)
    expect(input).toHaveValue('')
  })

  it('adds a new line on Shift+Enter instead of sending', async () => {
    const { fetchMock, input } = await renderAskPage(plan())
    await waitFor(() => expect(input).toBeEnabled())

    fireEvent.change(input, { target: { value: 'First line' } })
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: true })

    expect(fetchMock.mock.calls.map(([url]) => url)).not.toContainEqual(
      expect.stringMatching(/\/chat$/),
    )
  })

  it('keeps the question after a failure and answers on retry', async () => {
    const { input } = await renderAskPage(
      plan(),
      response({}, false, 503),
      response({
        ...answered,
        status: 'insufficient_evidence',
        citations: [],
        sources: [],
      }),
    )

    await askReady(input, 'What is missing?')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Something went wrong while answering.',
    )
    expect(input).toHaveValue('What is missing?')

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(
      await screen.findByText(/couldn.t find enough in your documents/),
    ).toBeInTheDocument()
    expect(input).toHaveValue('')
  })

  it('explains when documents are not indexed and blocks asking', async () => {
    const { input } = await renderAskPage(response({}, false, 404))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      "Your documents haven't been indexed yet.",
    )
    expect(
      screen.getByRole('link', { name: 'Review folders' }),
    ).toHaveAttribute('href', '/sources/folders')
    expect(input).toBeDisabled()
  })

  it('says when the demo has hit a limit', async () => {
    const { input } = await renderAskPage(
      plan(),
      response(
        { detail: 'The demo has answered all the questions it can for today.' },
        false,
        429,
      ),
    )

    await askReady(input, 'Who founded Larkspur?')

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The demo has answered all the questions it can for today.',
    )
    expect(input).toHaveValue('Who founded Larkspur?')
  })

  it('renews an expired demo session and answers the question', async () => {
    localStorage.setItem(DEMO_FLAG, '1')
    viewerKind = 'demo'
    const { fetchMock, input } = await renderAskPage(
      plan(),
      response({}, false, 401),
      response(answered),
    )

    await askReady(input, 'When does the beta start?')

    expect(
      await screen.findByText(
        'The private beta starts two weeks before the launch.',
      ),
    ).toBeInTheDocument()
    const urls = fetchMock.mock.calls.map(([url]) => url)
    expect(urls.filter((url) => url.endsWith('/demo/session'))).toHaveLength(1)
    expect(urls.filter((url) => url.endsWith('/chat'))).toHaveLength(2)
  })

  it('renews an expired demo session when the page opens', async () => {
    localStorage.setItem(DEMO_FLAG, '1')
    viewerKind = 'none'
    const { input } = await renderAskPage(response({}, false, 401), plan())

    await waitFor(() => expect(input).toBeEnabled())
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('says the demo needs cookies when a renewed session is refused too', async () => {
    localStorage.setItem(DEMO_FLAG, '1')
    viewerKind = 'none'
    await renderAskPage(response({}, false, 401), response({}, false, 401))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The demo needs cookies for this site.',
    )
    expect(
      screen.queryByRole('link', { name: 'Reconnect Google' }),
    ).not.toBeInTheDocument()
  })

  it('asks a Google user to reconnect, even after an old demo', async () => {
    localStorage.setItem(DEMO_FLAG, '1')
    viewerKind = 'google'
    const { fetchMock } = await renderAskPage(response({}, false, 401))

    // Seeing a Google account clears the demo memory, so its 401 is not a demo's.
    await waitFor(() => expect(localStorage.getItem(DEMO_FLAG)).toBeNull())
    expect(
      await screen.findByRole('link', { name: 'Reconnect Google' }),
    ).toBeInTheDocument()
    const urls = fetchMock.mock.calls.map(([url]) => url)
    expect(urls.some((url) => url.endsWith('/demo/session'))).toBe(false)
  })

  it('asks the user to reconnect when Google access is gone', async () => {
    await renderAskPage(response({}, false, 401))

    expect(
      await screen.findByRole('link', { name: 'Reconnect Google' }),
    ).toHaveAttribute('href', '/settings')
  })
})
