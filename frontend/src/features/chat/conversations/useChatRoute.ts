import { useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import { CHAT_GONE } from '../api'
import { useAsk } from '../useAsk'
import { useSavedChat } from './useSavedChat'

/** The Ask thread kept in step with ?chat=<id>, plus a notice when that chat has gone. */
export function useChatRoute() {
  const { chat: urlChatId } = useSearch({ from: '/app/ask' })
  const navigate = useNavigate()
  const [notice, setNotice] = useState<string | null>(null)
  const thread = useAsk(
    (id) => void navigate({ to: '/ask', search: { chat: id }, replace: true }),
  )
  useSavedChat(urlChatId, thread.chatId, {
    openChat: (chat) => {
      setNotice(null)
      thread.openChat(chat)
    },
    newChat: thread.newChat,
    onMissing: () => {
      setNotice(CHAT_GONE)
      void navigate({ to: '/ask', search: {}, replace: true })
    },
  })
  return { ...thread, notice }
}
