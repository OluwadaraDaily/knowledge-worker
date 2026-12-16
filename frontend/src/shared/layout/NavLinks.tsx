import { Link } from '@tanstack/react-router'

import { useViewer } from '../lib/viewer'
import { navItemsFor } from './navItems'

/** Labels are always shown in the drawer; the rail hides them between md and lg. */
export function NavLinks({
  compact = false,
  onNavigate,
}: {
  compact?: boolean
  onNavigate?: () => void
}) {
  const items = navItemsFor(useViewer())
  return (
    <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
      {items.map(({ to, label, icon: Icon }) => (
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
