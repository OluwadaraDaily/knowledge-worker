import { ArrowUp } from 'lucide-react'
import { useLayoutEffect, useRef } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'

const MAX_LENGTH = 4000

export function Composer({
  value,
  onChange,
  onSubmit,
  disabled,
  busy,
  placeholder,
}: {
  value: string
  onChange: (value: string) => void
  onSubmit: () => void
  disabled: boolean
  busy: boolean
  placeholder: string
}) {
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const canSend = !disabled && !busy && value.trim().length > 0

  // Grow with the text up to the max height, then scroll.
  useLayoutEffect(() => {
    const textarea = textareaRef.current
    if (!textarea) return
    textarea.style.height = 'auto'
    textarea.style.height = `${textarea.scrollHeight}px`
  }, [value])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (canSend) onSubmit()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter sends, Shift+Enter adds a line; never send mid-IME composition.
    if (
      event.key === 'Enter' &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault()
      if (canSend) onSubmit()
    }
  }

  return (
    <form
      onSubmit={submit}
      aria-busy={busy}
      className={`rounded-xl border border-border bg-surface p-2 shadow-sm transition-[border-color,opacity] duration-150 focus-within:border-accent ${busy ? 'opacity-60' : ''}`}
    >
      <label htmlFor="question" className="sr-only">
        Ask a question
      </label>
      <textarea
        ref={textareaRef}
        id="question"
        name="question"
        rows={1}
        value={value}
        maxLength={MAX_LENGTH}
        placeholder={busy ? 'Answering…' : placeholder}
        disabled={disabled}
        // Read-only rather than disabled while answering, so focus stays for the next question.
        readOnly={busy}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        className="block max-h-48 w-full resize-none border-0 bg-transparent px-2 pt-1.5 font-sans text-base leading-6 text-text outline-none placeholder:text-subtle read-only:cursor-wait disabled:cursor-not-allowed"
      />
      <div className="flex items-center justify-between gap-3 pl-2">
        <span className="text-xs text-subtle">
          {value.length > MAX_LENGTH * 0.9
            ? `${value.length.toLocaleString()} / ${MAX_LENGTH.toLocaleString()}`
            : ''}
        </span>
        <button
          type="submit"
          disabled={!canSend}
          aria-label={busy ? 'Answering…' : 'Send question'}
          className="inline-flex size-8 cursor-pointer items-center justify-center rounded-full border-0 bg-accent text-accent-fg transition-[background-color,transform] duration-150 hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:scale-[0.96] disabled:cursor-not-allowed disabled:bg-hover disabled:text-subtle"
        >
          <ArrowUp className="size-4" aria-hidden="true" />
        </button>
      </div>
    </form>
  )
}
