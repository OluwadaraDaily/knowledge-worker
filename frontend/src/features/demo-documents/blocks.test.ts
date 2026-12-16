import { describe, expect, it } from 'vitest'

import { toBlocks } from './blocks'

describe('toBlocks', () => {
  it('reads headings, wrapped paragraphs and both kinds of list', () => {
    const content = [
      '# Refund policy',
      '',
      '## Unopened orders',
      '',
      'Return within 30 days',
      'of delivery.',
      '',
      '- Keep the receipt.',
      '- Use the label.',
      '1. Ship it.',
      '2. Wait for the refund.',
    ].join('\n')

    expect(toBlocks(content)).toEqual([
      { kind: 'heading', level: 1, text: 'Refund policy' },
      { kind: 'heading', level: 2, text: 'Unopened orders' },
      { kind: 'paragraph', text: 'Return within 30 days of delivery.' },
      {
        kind: 'list',
        ordered: false,
        items: ['Keep the receipt.', 'Use the label.'],
      },
      {
        kind: 'list',
        ordered: true,
        items: ['Ship it.', 'Wait for the refund.'],
      },
    ])
  })

  it('keeps other markdown and empty documents as plain text', () => {
    expect(toBlocks('')).toEqual([])
    expect(toBlocks('#### Deep\n> quoted')).toEqual([
      { kind: 'paragraph', text: '#### Deep > quoted' },
    ])
  })
})
