import { useEffect, useEffectEvent } from 'react'

import { fetchConversation } from './api'
import type { Conversation } from '../types'

/** Keeps the thread on the chat named in the URL: opens it, or clears for a new chat. */
export function useSavedChat(
  urlChatId: string | undefined,
  shownChatId: string | null,
  handlers: {
    openChat: (chat: Conversation) => void
    newChat: () => void
    onMissing: () => void
  },
) {
  const openChat = useEffectEvent(handlers.openChat)
  const newChat = useEffectEvent(handlers.newChat)
  const onMissing = useEffectEvent(handlers.onMissing)

  useEffect(() => {
    const wanted = urlChatId ?? null
    // After a first answer the thread already shows the chat the URL now names.
    if (wanted === shownChatId) return
    if (wanted === null) {
      newChat()
      return
    }
    let cancelled = false
    fetchConversation(wanted).then(
      (chat) => !cancelled && openChat(chat),
      () => !cancelled && onMissing(),
    )
    return () => {
      cancelled = true
    }
    // Only the URL drives this; the shown chat is read when it changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlChatId])
}
