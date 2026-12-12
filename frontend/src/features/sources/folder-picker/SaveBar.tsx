import { button } from '../../../shared/ui/styles'

const plural = (count: number, one: string, many: string) =>
  count === 1 ? `1 ${one}` : `${count} ${many}`

export function SaveBar({
  folderCount,
  docCount,
  saved,
  saving,
  canSave,
  label,
  onSave,
}: {
  folderCount: number
  docCount: number
  saved: boolean
  saving: boolean
  canSave: boolean
  label: string
  onSave: () => void
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="m-0 text-sm text-muted" aria-live="polite">
        {plural(folderCount, 'folder selected', 'folders selected')}
        {docCount > 0 && ` · ${plural(docCount, 'Doc', 'Docs')}`}
        {saved && ' · Saved'}
      </p>
      <button
        type="button"
        onClick={onSave}
        disabled={!canSave || saving}
        className={button()}
      >
        {saving ? 'Saving…' : label}
      </button>
    </div>
  )
}
