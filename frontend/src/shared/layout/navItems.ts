import {
  FlaskConical,
  FolderOpen,
  MessageSquareText,
  Settings,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

export type NavItem = {
  to: '/ask' | '/sources' | '/evals' | '/settings'
  label: string
  icon: LucideIcon
}

export const NAV_ITEMS: NavItem[] = [
  { to: '/ask', label: 'Ask', icon: MessageSquareText },
  { to: '/sources', label: 'Sources', icon: FolderOpen },
  { to: '/evals', label: 'Evaluations', icon: FlaskConical },
  { to: '/settings', label: 'Settings', icon: Settings },
]
