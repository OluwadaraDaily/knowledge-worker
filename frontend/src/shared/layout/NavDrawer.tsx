import { X } from 'lucide-react'
import type { RefObject } from 'react'

import { NavLinks } from './NavLinks'
import { iconButton } from './styles'
import { Wordmark } from './Wordmark'

/** The phone navigation, as a modal dialog opened from the header. */
export function NavDrawer({
  drawerRef,
}: {
  drawerRef: RefObject<HTMLDialogElement | null>
}) {
  const close = () => drawerRef.current?.close()
  return (
    <dialog
      ref={drawerRef}
      aria-label="Navigation"
      onClick={(event) => {
        // Clicks on the backdrop target the dialog itself.
        if (event.target === event.currentTarget) close()
      }}
      className="drawer fixed inset-y-0 left-0 m-0 h-dvh max-h-none w-72 max-w-[85vw] border-0 border-r border-solid border-border bg-sidebar p-0 text-text"
    >
      <div className="flex h-full flex-col gap-6 px-3 py-4">
        <div className="flex items-center justify-between pl-2.5">
          <Wordmark />
          <button
            type="button"
            className={iconButton}
            onClick={close}
            aria-label="Close navigation"
          >
            <X className="size-[18px]" aria-hidden="true" />
          </button>
        </div>
        <nav aria-label="Main">
          <NavLinks onNavigate={close} />
        </nav>
      </div>
    </dialog>
  )
}
