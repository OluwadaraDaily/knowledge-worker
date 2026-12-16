import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { Thinking } from './Thinking'

describe('Thinking', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('moves through the stages and announces itself once', () => {
    render(<Thinking />)
    const status = screen.getByRole('status')

    expect(screen.getByText('Searching your documents')).toBeInTheDocument()
    act(() => vi.advanceTimersByTime(1800))
    expect(screen.getByText('Reading the best matches')).toBeInTheDocument()
    act(() => vi.advanceTimersByTime(2700))
    expect(screen.getByText('Writing the answer')).toBeInTheDocument()
    act(() => vi.advanceTimersByTime(60_000))
    expect(screen.getByText('Writing the answer')).toBeInTheDocument()

    // The live region never changes, so a screen reader hears one line, not three.
    expect(status).toHaveTextContent('Answering your question')
    expect(screen.getAllByRole('status')).toHaveLength(1)
  })

  it('stops its timers when the answer arrives', () => {
    const { unmount } = render(<Thinking />)
    unmount()

    expect(vi.getTimerCount()).toBe(0)
  })
})
