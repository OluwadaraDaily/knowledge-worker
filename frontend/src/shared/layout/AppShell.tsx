import { Outlet } from '@tanstack/react-router'
import { Menu } from 'lucide-react'
import { useRef } from 'react'

import { ThemeToggle } from '../theme/ThemeToggle'
import { DemoBanner } from './DemoBanner'
import { NavDrawer } from './NavDrawer'
import { Sidebar } from './Sidebar'
import { iconButton } from './styles'
import { Wordmark } from './Wordmark'

export function AppShell() {
  const drawerRef = useRef<HTMLDialogElement>(null)

  return (
    <div className="min-h-dvh bg-bg font-sans text-text antialiased">
      <Sidebar />
      <NavDrawer drawerRef={drawerRef} />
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
            <DemoBanner />
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
