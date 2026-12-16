import { toBlocks } from './blocks'

const heading = {
  1: 'm-0 text-2xl font-semibold tracking-tight text-text',
  2: 'm-0 mt-8 text-lg font-semibold tracking-tight text-text',
  3: 'm-0 mt-6 text-base font-semibold text-text',
}

/** A sample document set for reading: its own headings, paragraphs and lists. */
export function DocumentBody({ content }: { content: string }) {
  return (
    <div className="flex max-w-prose flex-col gap-3 text-base leading-relaxed text-muted">
      {toBlocks(content).map((block, index) => {
        if (block.kind === 'heading') {
          const Tag = `h${block.level}` as const
          return (
            <Tag key={index} className={heading[block.level]}>
              {block.text}
            </Tag>
          )
        }
        if (block.kind === 'list') {
          const List = block.ordered ? 'ol' : 'ul'
          return (
            <List
              key={index}
              className={`m-0 flex flex-col gap-1.5 pl-5 ${block.ordered ? 'list-decimal' : 'list-disc'}`}
            >
              {block.items.map((item, itemIndex) => (
                <li key={itemIndex}>{item}</li>
              ))}
            </List>
          )
        }
        return (
          <p key={index} className="m-0">
            {block.text}
          </p>
        )
      })}
    </div>
  )
}
