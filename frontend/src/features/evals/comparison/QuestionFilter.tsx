const toggleButton =
  'cursor-pointer rounded-md border-0 px-2.5 py-1 text-sm font-medium transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

const OPTIONS = [
  { label: 'Differences', value: true },
  { label: 'All questions', value: false },
]

export function QuestionFilter({
  onlyDifferences,
  onChange,
}: {
  onlyDifferences: boolean
  onChange: (onlyDifferences: boolean) => void
}) {
  return (
    <div
      role="group"
      aria-label="Questions to show"
      className="flex gap-0.5 rounded-lg bg-hover p-0.5"
    >
      {OPTIONS.map((option) => (
        <button
          key={option.label}
          type="button"
          aria-pressed={onlyDifferences === option.value}
          onClick={() => onChange(option.value)}
          className={`${toggleButton} ${
            onlyDifferences === option.value
              ? 'bg-surface text-text shadow-sm'
              : 'bg-transparent text-muted hover:text-text'
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}
