import { Link } from '@tanstack/react-router'
import { MessagesSquare, SquarePen } from 'lucide-react'
import { useRef } from 'react'

import { button } from '../../../shared/ui/styles'
import { ChatsPanel } from './ChatsPanel'

/** New chat and the saved-chats panel, above the thread. */
export function ChatToolbar({ openChatId }: { openChatId: string | null }) {
  const panelRef = useRef<HTMLDialogElement>(null)

  return (
    <div className="sticky top-14 z-[5] flex justify-end gap-2 bg-bg/90 py-2 backdrop-blur">
      <Link to="/ask" search={{}} className={button('secondary')}>
        <SquarePen className="size-4" aria-hidden="true" />
        New chat
      </Link>
      <button
        type="button"
        className={button('secondary')}
        onClick={() => panelRef.current?.showModal()}
      >
        <MessagesSquare className="size-4" aria-hidden="true" />
        Chats
      </button>
      <ChatsPanel panelRef={panelRef} openChatId={openChatId} />
    </div>
  )
}
