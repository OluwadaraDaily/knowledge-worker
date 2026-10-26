export type Theme = 'light' | 'dark'

// Must match the inline script in index.html that applies the theme before first paint.
export const THEME_STORAGE_KEY = 'theme'
// ease-in-out (not ease-out) so the circle visibly travels instead of covering
// most of the screen in the first frames.
const SWEEP_DURATION_MS = 650
const SWEEP_EASING = 'cubic-bezier(0.77, 0, 0.175, 1)'

export function currentTheme(): Theme {
  return document.documentElement.classList.contains('dark') ? 'dark' : 'light'
}

function setTheme(theme: Theme) {
  document.documentElement.classList.toggle('dark', theme === 'dark')
  try {
    localStorage.setItem(THEME_STORAGE_KEY, theme)
  } catch {
    // Private mode or blocked storage: the theme still applies for this visit.
  }
}

/**
 * Switch theme, revealing the new one as a circle growing from (x, y).
 * Falls back to an instant switch without View Transitions or with reduced motion.
 */
export function switchTheme(theme: Theme, x: number, y: number) {
  const reduceMotion = window.matchMedia?.(
    '(prefers-reduced-motion: reduce)',
  ).matches
  if (!document.startViewTransition || reduceMotion) {
    setTheme(theme)
    return
  }

  const transition = document.startViewTransition(() => setTheme(theme))
  const radius = Math.hypot(
    Math.max(x, window.innerWidth - x),
    Math.max(y, window.innerHeight - y),
  )
  void transition.ready.then(() => {
    document.documentElement.animate(
      {
        clipPath: [
          `circle(0px at ${x}px ${y}px)`,
          `circle(${radius}px at ${x}px ${y}px)`,
        ],
      },
      {
        duration: SWEEP_DURATION_MS,
        easing: SWEEP_EASING,
        pseudoElement: '::view-transition-new(root)',
      },
    )
  })
}
