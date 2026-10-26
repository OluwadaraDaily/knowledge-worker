/** Temporary content for app sections whose redesign lands in a later chunk. */
export function PlaceholderPage({
  title,
  description,
}: {
  title: string
  description: string
}) {
  return (
    <section className="pt-8 md:pt-16">
      <h1 className="m-0 text-2xl font-semibold tracking-tight text-text">
        {title}
      </h1>
      <p className="mt-2 mb-0 max-w-prose text-base leading-relaxed text-muted">
        {description}
      </p>
    </section>
  )
}
