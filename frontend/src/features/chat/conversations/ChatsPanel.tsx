import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { X } from 'lucide-react'
import type { RefObject } from 'react'

import { iconButton } from '../../../shared/layout/styles'
import { timeAgo } from '../../../shared/lib/time'
import { LoadError } from '../../../shared/ui/LoadError'
import { CONVERSATIONS_QUERY_KEY, fetchConversations } from './api'

const MAX_CHATS = 20

/** Saved chats, newest first, in a panel that slides in from the right. */
export function ChatsPanel({
  panelRef,
  openChatId,
}: {
  panelRef: RefObject<HTMLDialogElement | null>
  openChatId: string | null
}) {
  const chats = useQuery({
    queryKey: CONVERSATIONS_QUERY_KEY,
    queryFn: fetchConversations,
    retry: false,
  })
  const close = () => panelRef.current?.close()

  return (
    <dialog
      ref={panelRef}
      aria-labelledby="chats-title"
      onClick={(event) => {
        // Clicks on the backdrop target the dialog itself.
        if (event.target === event.currentTarget) close()
      }}
      className="sheet fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-80 max-w-[85vw] border-0 border-l border-solid border-border bg-sidebar p-0 text-text"
    >
      <div className="flex h-full flex-col gap-4 px-3 py-4">
        <div className="flex items-center justify-between pl-2.5">
          <h2 id="chats-title" className="m-0 text-base font-semibold">
            Chats
          </h2>
          <button
            type="button"
            className={iconButton}
            onClick={close}
            aria-label="Close chats"
          >
            <X className="size-[18px]" aria-hidden="true" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto">
          {chats.isPending ? (
            <p className="m-0 px-2.5 text-sm text-muted">Loading your chats…</p>
          ) : chats.isError ? (
            <div className="px-2.5">
              <LoadError
                message={chats.error.message}
                onRetry={() => void chats.refetch()}
                retrying={chats.isFetching}
              />
            </div>
          ) : chats.data.length === 0 ? (
            <p className="m-0 px-2.5 text-sm text-muted">
              No saved chats yet. Each chat is saved here as you ask.
            </p>
          ) : (
            <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
              {chats.data.map((chat) => (
                <li key={chat.id}>
                  <Link
                    to="/ask"
                    search={{ chat: chat.id }}
                    onClick={close}
                    aria-current={chat.id === openChatId ? 'page' : undefined}
                    className="flex flex-col gap-0.5 rounded-md px-2.5 py-2 text-sm no-underline transition-colors duration-150 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent aria-[current=page]:bg-hover"
                  >
                    <span className="truncate font-medium text-text">
                      {chat.title}
                    </span>
                    <span className="text-xs text-subtle">
                      {timeAgo(chat.updated_at)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
        <p className="m-0 border-t border-border px-2.5 pt-3 text-xs text-subtle">
          Only your {MAX_CHATS} most recent chats are kept. Starting another
          removes the oldest.
        </p>
      </div>
    </dialog>
  )
}
