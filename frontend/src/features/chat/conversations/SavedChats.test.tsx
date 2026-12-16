import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest'

import App from '../../../app/App'
import { createAppRouter } from '../../../app/router'

type Reply = { status: number; body?: unknown }
type Route = Reply | ((init?: RequestInit) => Reply)

const answer = (text: string, chat: string) => ({
  status: 'answered',
  answer: text,
  strategy: 'hybrid',
  citations: [],
  sources: [],
  conversation_id: chat,
})

const savedChat = {
  id: 'chat-1',
  title: 'Who founded Larkspur?',
  updated_at: new Date().toISOString(),
  turns: [
    {
      question: 'Who founded Larkspur?',
      answer: answer('Amara and Tom.', 'chat-1'),
    },
    { question: 'And when?', answer: answer('In 2015.', 'chat-1') },
  ],
}

function stubApi(routes: Record<string, Route>) {
  const calls: { key: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init?: RequestInit) => {
      const key = `${init?.method ?? 'GET'} ${url.replace(/^.*\/api\/v1/, '')}`
      calls.push({
        key,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      })
      const route = routes[key]
      const reply =
        typeof route === 'function' ? route(init) : (route ?? { status: 404 })
      return Promise.resolve({
        ok: reply.status < 400,
        status: reply.status,
        json: async () => reply.body,
      })
    }),
  )
  return calls
}

const base: Record<string, Route> = {
  'GET /viewer': { status: 200, body: { kind: 'google', is_owner: true } },
  'GET /search/processing-plans/active': {
    status: 200,
    body: { id: 'plan-1', name: 'p' },
  },
  'GET /conversations': { status: 200, body: [savedChat] },
}

async function renderAt(path: string) {
  window.history.replaceState({}, '', path)
  const router = createAppRouter()
  render(<App router={router} />)
  const input = await screen.findByRole('textbox', { name: 'Ask a question' })
  await waitFor(() => expect(input).toBeEnabled())
  return { router, input }
}

function send(input: HTMLElement, text: string) {
  fireEvent.change(input, { target: { value: text } })
  fireEvent.keyDown(input, { key: 'Enter' })
}

describe('saved chats', () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = vi.fn()
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute('open', '')
    }
    HTMLDialogElement.prototype.close = function () {
      this.removeAttribute('open')
    }
  })
  // Reopening a chat brings its latest turn into view, which reads the motion setting.
  beforeEach(() => vi.stubGlobal('matchMedia', () => ({ matches: false })))
  afterEach(() => vi.unstubAllGlobals())

  it('puts a new chat in the address after its first answer', async () => {
    stubApi({
      ...base,
      'POST /chat': { status: 200, body: answer('Amara and Tom.', 'chat-9') },
    })
    const { router, input } = await renderAt('/ask')

    send(input, 'Who founded Larkspur?')

    await screen.findByText('Amara and Tom.')
    await waitFor(() =>
      expect(router.state.location.search).toEqual({ chat: 'chat-9' }),
    )
  })

  it('reopens a saved chat and adds the next question to it', async () => {
    const calls = stubApi({
      ...base,
      'GET /conversations/chat-1': { status: 200, body: savedChat },
      'POST /chat': { status: 200, body: answer('Leeds.', 'chat-1') },
    })
    const { input } = await renderAt('/ask?chat=chat-1')

    expect(await screen.findByText('In 2015.')).toBeInTheDocument()
    expect(
      screen.getByRole('heading', { name: 'Who founded Larkspur?' }),
    ).toBeInTheDocument()
    send(input, 'And where?')

    await screen.findByText('Leeds.')
    const chat = calls.find(({ key }) => key === 'POST /chat')
    expect(chat?.body).toMatchObject({
      question: 'And where?',
      conversation_id: 'chat-1',
    })
  })

  it('starts an empty chat from New chat', async () => {
    stubApi({
      ...base,
      'GET /conversations/chat-1': { status: 200, body: savedChat },
    })
    const { router } = await renderAt('/ask?chat=chat-1')
    await screen.findByText('In 2015.')

    fireEvent.click(screen.getByRole('link', { name: 'New chat' }))

    expect(
      await screen.findByRole('heading', { name: 'What do you want to know?' }),
    ).toBeInTheDocument()
    expect(screen.queryByText('In 2015.')).not.toBeInTheDocument()
    expect(router.state.location.search).toEqual({})
  })

  it('says when a linked chat is gone and starts a new one', async () => {
    stubApi(base)
    const { router } = await renderAt('/ask?chat=deleted')

    expect(await screen.findByRole('status')).toHaveTextContent(
      'That chat is no longer available. A new chat has started.',
    )
    await waitFor(() => expect(router.state.location.search).toEqual({}))
  })

  it('starts a new chat when the open one was deleted meanwhile', async () => {
    const calls = stubApi({
      ...base,
      'GET /conversations/chat-1': { status: 200, body: savedChat },
      'POST /chat': (init) =>
        JSON.parse(String(init?.body)).conversation_id
          ? { status: 404, body: { detail: 'That chat was not found' } }
          : { status: 200, body: answer('Leeds.', 'chat-2') },
    })
    const { router, input } = await renderAt('/ask?chat=chat-1')
    await screen.findByText('In 2015.')

    send(input, 'And where?')

    expect(await screen.findByText('Leeds.')).toBeInTheDocument()
    expect(calls.filter(({ key }) => key === 'POST /chat')).toHaveLength(2)
    await waitFor(() =>
      expect(router.state.location.search).toEqual({ chat: 'chat-2' }),
    )
  })

  it('lists saved chats, marks the open one and says only 20 are kept', async () => {
    stubApi({
      ...base,
      'GET /conversations/chat-1': { status: 200, body: savedChat },
    })
    await renderAt('/ask?chat=chat-1')
    await screen.findByText('In 2015.')

    fireEvent.click(screen.getByRole('button', { name: 'Chats' }))

    const panel = screen.getByRole('dialog', { name: 'Chats' })
    const link = await within(panel).findByRole('link', {
      name: /Who founded Larkspur\?/,
    })
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(link).toHaveAttribute('href', '/ask?chat=chat-1')
    expect(panel).toHaveTextContent('Only your 20 most recent chats are kept.')
  })
})
