import { Link } from '@tanstack/react-router'

import { NavLinks } from './NavLinks'
import { Wordmark } from './Wordmark'

/** Rail on tablet, full sidebar on desktop. */
export function Sidebar() {
  return (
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
  )
}
