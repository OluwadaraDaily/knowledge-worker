import {
  FlaskConical,
  FolderOpen,
  MessageSquareText,
  Settings,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import type { Viewer } from '../lib/viewer'

export type NavItem = {
  to: '/ask' | '/sources' | '/evals' | '/settings'
  label: string
  icon: LucideIcon
  /** Who may open it: anyone (the demo too), a Google account, or only the owner. */
  access: 'anyone' | 'google' | 'owner'
}

export const NAV_ITEMS: NavItem[] = [
  { to: '/ask', label: 'Ask', icon: MessageSquareText, access: 'anyone' },
  { to: '/sources', label: 'Sources', icon: FolderOpen, access: 'google' },
  { to: '/evals', label: 'Evaluations', icon: FlaskConical, access: 'owner' },
  { to: '/settings', label: 'Settings', icon: Settings, access: 'google' },
]

/** Every item until the viewer is known, so a slow check never empties the nav. */
export function navItemsFor(viewer: Viewer | undefined): NavItem[] {
  if (viewer === undefined) return NAV_ITEMS
  return NAV_ITEMS.filter(
    ({ access }) =>
      access === 'anyone' ||
      (access === 'google' && viewer.kind !== 'demo') ||
      (access === 'owner' && viewer.kind !== 'demo' && viewer.is_owner),
  )
}
