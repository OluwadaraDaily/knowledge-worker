export function Thinking() {
  return (
    <div role="status" className="flex flex-col gap-2.5">
      <span className="text-sm text-muted">Searching your documents…</span>
      {['w-full', 'w-11/12', 'w-2/3'].map((width) => (
        <span
          key={width}
          aria-hidden="true"
          className={`h-3 ${width} animate-pulse rounded bg-hover motion-reduce:animate-none`}
        />
      ))}
    </div>
  )
}
