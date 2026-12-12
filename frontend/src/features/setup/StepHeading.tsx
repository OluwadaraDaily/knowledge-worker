export function StepHeading({
  title,
  children,
}: {
  title: string
  children: string
}) {
  return (
    <header>
      <h1 className="m-0 text-2xl font-semibold tracking-tight text-text">
        {title}
      </h1>
      <p className="m-0 mt-1.5 max-w-prose text-base leading-relaxed text-muted">
        {children}
      </p>
    </header>
  )
}
