export type DemoDocumentSummary = { slug: string; title: string }

export type DemoDocument = DemoDocumentSummary & { content: string }

/** One block of a sample document, as the reader draws it. */
export type Block =
  | { kind: 'heading'; level: 1 | 2 | 3; text: string }
  | { kind: 'paragraph'; text: string }
  | { kind: 'list'; ordered: boolean; items: string[] }
