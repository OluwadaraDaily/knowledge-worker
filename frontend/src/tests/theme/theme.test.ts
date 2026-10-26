import { afterEach, describe, expect, it, vi } from 'vitest'

import { currentTheme, switchTheme } from '../../theme/theme'

function mockReducedMotion(reduce: boolean) {
  vi.stubGlobal('matchMedia', vi.fn().mockReturnValue({ matches: reduce }))
}

describe('switchTheme', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.documentElement.classList.remove('dark')
    localStorage.clear()
    delete (document as Partial<Document>).startViewTransition
  })

  it('switches instantly and remembers the choice without view transitions', () => {
    mockReducedMotion(false)

    switchTheme('dark', 10, 10)

    expect(currentTheme()).toBe('dark')
    expect(localStorage.getItem('theme')).toBe('dark')
  })

  it('reveals the new theme as a circle growing from the toggle', async () => {
    mockReducedMotion(false)
    const animate = vi.fn()
    document.documentElement.animate = animate
    const ready = Promise.resolve()
    document.startViewTransition = vi.fn((update) => {
      ;(update as () => void)()
      return { ready } as unknown as ViewTransition
    })
    window.innerWidth = 1000
    window.innerHeight = 800

    switchTheme('dark', 960, 20)
    await ready

    expect(currentTheme()).toBe('dark')
    const [keyframes, options] = animate.mock.calls[0]
    // Radius reaches the farthest corner (bottom-left) from the toggle.
    expect(keyframes.clipPath).toEqual([
      'circle(0px at 960px 20px)',
      `circle(${Math.hypot(960, 780)}px at 960px 20px)`,
    ])
    expect(options.pseudoElement).toBe('::view-transition-new(root)')
  })

  it('skips the sweep when the user prefers reduced motion', () => {
    mockReducedMotion(true)
    const startViewTransition = vi.fn()
    document.startViewTransition = startViewTransition

    switchTheme('dark', 10, 10)

    expect(startViewTransition).not.toHaveBeenCalled()
    expect(currentTheme()).toBe('dark')
  })

  it('still switches when storage is blocked', () => {
    mockReducedMotion(false)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })

    switchTheme('dark', 10, 10)

    expect(currentTheme()).toBe('dark')
    vi.restoreAllMocks()
  })
})
