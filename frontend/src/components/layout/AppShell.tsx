import { Link, Outlet } from '@tanstack/react-router'
import { FolderOpen, Menu, MessageSquareText, Settings, X } from 'lucide-react'
import { useRef } from 'react'
import type { LucideIcon } from 'lucide-react'

import { ThemeToggle } from '../../theme/ThemeToggle'

type NavItem = {
  to: '/ask' | '/sources' | '/settings'
  label: string
  icon: LucideIcon
}

const NAV_ITEMS: NavItem[] = [
  { to: '/ask', label: 'Ask', icon: MessageSquareText },
  { to: '/sources', label: 'Sources', icon: FolderOpen },
  { to: '/settings', label: 'Settings', icon: Settings },
]

const iconButton =
  'inline-flex size-9 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent text-muted transition-colors duration-150 hover:bg-hover hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

function Wordmark() {
  return (
    <Link
      to="/ask"
      className="flex items-center gap-2 rounded-md text-sm font-semibold tracking-tight text-text no-underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      <span
        className="size-2.5 shrink-0 rounded-[3px] bg-accent"
        aria-hidden="true"
      />
      <span>Knowledge Worker</span>
    </Link>
  )
}

/** Labels are always shown in the drawer; the rail hides them between md and lg. */
function NavLinks({
  compact = false,
  onNavigate,
}: {
  compact?: boolean
  onNavigate?: () => void
}) {
  return (
    <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
      {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
        <li key={to}>
          <Link
            to={to}
            onClick={onNavigate}
            title={compact ? label : undefined}
            className="group flex items-center gap-3 rounded-md px-2.5 py-2 text-sm font-medium text-muted no-underline transition-colors duration-150 hover:bg-hover hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent data-[status=active]:bg-hover data-[status=active]:text-text"
          >
            <Icon
              className="size-[18px] shrink-0 group-data-[status=active]:text-accent"
              aria-hidden="true"
            />
            <span className={compact ? 'sr-only lg:not-sr-only' : undefined}>
              {label}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  )
}

export function AppShell() {
  const drawerRef = useRef<HTMLDialogElement>(null)
  const closeDrawer = () => drawerRef.current?.close()

  return (
    <div className="min-h-dvh bg-bg font-sans text-text antialiased">
      {/* Rail on tablet, full sidebar on desktop. */}
      <aside className="fixed inset-y-0 left-0 hidden w-16 flex-col gap-6 border-r border-border bg-sidebar px-3 py-4 md:flex lg:w-60">
        <div className="hidden px-2.5 lg:block">
          <Wordmark />
        </div>
        <Link
          to="/ask"
          aria-label="Knowledge Worker home"
          className="mx-auto mt-1 block size-2.5 rounded-[3px] bg-accent lg:hidden"
        />
        <nav aria-label="Main">
          <NavLinks compact />
        </nav>
      </aside>

      <dialog
        ref={drawerRef}
        aria-label="Navigation"
        onClick={(event) => {
          // Clicks on the backdrop target the dialog itself.
          if (event.target === event.currentTarget) closeDrawer()
        }}
        className="drawer fixed inset-y-0 left-0 m-0 h-dvh max-h-none w-72 max-w-[85vw] border-0 border-r border-solid border-border bg-sidebar p-0 text-text"
      >
        <div className="flex h-full flex-col gap-6 px-3 py-4">
          <div className="flex items-center justify-between pl-2.5">
            <Wordmark />
            <button
              type="button"
              className={iconButton}
              onClick={closeDrawer}
              aria-label="Close navigation"
            >
              <X className="size-[18px]" aria-hidden="true" />
            </button>
          </div>
          <nav aria-label="Main">
            <NavLinks onNavigate={closeDrawer} />
          </nav>
        </div>
      </dialog>

      <div className="flex min-h-dvh flex-col md:pl-16 lg:pl-60">
        <header className="sticky top-0 z-10 flex h-14 items-center justify-between gap-3 bg-bg/90 px-3 backdrop-blur md:justify-end md:px-5">
          <div className="flex items-center gap-1 md:hidden">
            <button
              type="button"
              className={iconButton}
              onClick={() => drawerRef.current?.showModal()}
              aria-label="Open navigation"
            >
              <Menu className="size-[18px]" aria-hidden="true" />
            </button>
            <Wordmark />
          </div>
          <ThemeToggle />
        </header>
        <main className="flex-1 px-4 pb-10 md:px-8">
          <div className="mx-auto w-full max-w-3xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
