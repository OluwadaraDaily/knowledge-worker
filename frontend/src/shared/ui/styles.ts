const buttonBase =
  'inline-flex cursor-pointer items-center justify-center gap-2 rounded-lg text-sm font-medium no-underline transition-[background-color,transform] duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60'

const buttonVariants = {
  primary:
    'border-0 bg-accent text-accent-fg hover:bg-accent-hover focus-visible:outline-accent',
  secondary:
    'border border-border bg-surface text-text hover:bg-hover focus-visible:outline-accent',
  danger:
    'border-0 bg-danger text-danger-fg hover:bg-danger-hover focus-visible:outline-danger',
}

const buttonSizes = { md: 'h-9 px-3.5', lg: 'h-10 px-4' }

/** Classes for a button, or a link styled as one. */
export function button(
  variant: keyof typeof buttonVariants = 'primary',
  size: keyof typeof buttonSizes = 'md',
) {
  return `${buttonBase} ${buttonSizes[size]} ${buttonVariants[variant]}`
}

/** An inline text link; it takes its font size from the surrounding text. */
export const link =
  'rounded-sm text-accent no-underline hover:text-accent-hover hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

/** A <button> that looks like a text link. */
export const linkButton = `cursor-pointer border-0 bg-transparent p-0 text-sm ${link}`
