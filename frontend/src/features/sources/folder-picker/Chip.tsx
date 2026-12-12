import { FileText, Folder, X } from 'lucide-react'

export function Chip({
  name,
  title,
  icon,
  onRemove,
}: {
  name: string
  title: string
  icon: 'folder' | 'doc'
  onRemove: () => void
}) {
  const Icon = icon === 'folder' ? Folder : FileText
  return (
    <li
      title={title}
      className="flex max-w-full items-center gap-1 rounded-md border border-border bg-surface py-1 pr-1 pl-2 text-sm text-text"
    >
      <Icon className="size-3.5 shrink-0 text-subtle" aria-hidden="true" />
      <span className="truncate">{name}</span>
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${name}`}
        className="inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded border-0 bg-transparent text-subtle transition-colors duration-150 hover:bg-hover hover:text-text focus-visible:outline-2 focus-visible:outline-accent"
      >
        <X className="size-3.5" aria-hidden="true" />
      </button>
    </li>
  )
}
