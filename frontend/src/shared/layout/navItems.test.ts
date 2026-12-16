import { describe, expect, it } from 'vitest'

import { navItemsFor } from './navItems'

const labels = (...args: Parameters<typeof navItemsFor>) =>
  navItemsFor(...args).map((item) => item.label)

describe('navItemsFor', () => {
  it('shows each viewer only what they can open', () => {
    expect(labels({ kind: 'demo', is_owner: false })).toEqual(['Ask'])
    expect(labels({ kind: 'google', is_owner: false })).toEqual([
      'Ask',
      'Sources',
      'Settings',
    ])
    expect(labels({ kind: 'google', is_owner: true })).toEqual([
      'Ask',
      'Sources',
      'Evaluations',
      'Settings',
    ])
  })

  it('keeps every item until the viewer is known', () => {
    expect(labels(undefined)).toHaveLength(4)
  })
})
