import { Link } from '@tanstack/react-router'

export function Wordmark() {
  return (
    <Link
      to="/ask"
      className="flex items-center gap-2 rounded-md text-sm font-semibold tracking-tight text-text no-underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
    >
      <span
        className="size-2.5 shrink-0 rounded-[3px] bg-accent"
        aria-hidden="true"
      />
      <span>Knowledge Worker</span>
    </Link>
  )
}
