import { Moon, Sun } from 'lucide-react'
import { useState } from 'react'
import type { MouseEvent } from 'react'

import { currentTheme, switchTheme } from './theme'

export function ThemeToggle() {
  const [theme, setThemeState] = useState(currentTheme)
  const next = theme === 'dark' ? 'light' : 'dark'

  function toggle(event: MouseEvent<HTMLButtonElement>) {
    const rect = event.currentTarget.getBoundingClientRect()
    switchTheme(next, rect.left + rect.width / 2, rect.top + rect.height / 2)
    setThemeState(next)
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={`Switch to ${next} theme`}
      title={`Switch to ${next} theme`}
      className="inline-flex size-9 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent text-muted transition-colors duration-150 hover:bg-hover hover:text-text focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      {theme === 'dark' ? (
        <Sun className="size-[18px]" aria-hidden="true" />
      ) : (
        <Moon className="size-[18px]" aria-hidden="true" />
      )}
    </button>
  )
}
