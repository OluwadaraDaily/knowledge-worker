import type { Block } from './types'

const LIST_ITEM = /^(?:([-*])|(\d+)\.)\s+(.*)$/

/**
 * Splits a sample document into headings, paragraphs and lists: the only structure the
 * sample docs use. Other markdown shows as plain text.
 */
export function toBlocks(content: string): Block[] {
  const blocks: Block[] = []
  let paragraph: string[] = []
  const flush = () => {
    if (paragraph.length)
      blocks.push({ kind: 'paragraph', text: paragraph.join(' ') })
    paragraph = []
  }

  for (const rawLine of content.split('\n')) {
    const line = rawLine.trim()
    const heading = /^(#{1,3})\s+(.*)$/.exec(line)
    const item = LIST_ITEM.exec(line)
    if (!line) {
      flush()
    } else if (heading) {
      flush()
      const level = heading[1].length as 1 | 2 | 3
      blocks.push({ kind: 'heading', level, text: heading[2] })
    } else if (item) {
      flush()
      const ordered = item[2] !== undefined
      const last = blocks.at(-1)
      if (last?.kind === 'list' && last.ordered === ordered)
        last.items.push(item[3])
      else blocks.push({ kind: 'list', ordered, items: [item[3]] })
    } else {
      paragraph.push(line)
    }
  }
  flush()
  return blocks
}
