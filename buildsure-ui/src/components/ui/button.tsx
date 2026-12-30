import { cva, type VariantProps } from 'class-variance-authority'
import { Loader2 } from 'lucide-react'
import { Slot } from 'radix-ui'
import type { ComponentProps } from 'react'
import { cn } from '@/utils/cn'

const styles = cva(
  'inline-flex shrink-0 items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition-colors disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'bg-primary-hover text-white hover:brightness-110',
        secondary: 'border border-line-strong/50 bg-surface text-ink hover:bg-muted',
        ghost: 'text-ink-soft hover:bg-muted hover:text-ink',
        danger: 'bg-[#dc2626] text-white hover:brightness-110',
        link: 'h-auto px-0 text-primary-text underline-offset-4 hover:underline',
      },
      size: { sm: 'h-9 px-3.5 text-sm', md: 'h-10 px-4 text-sm', icon: 'size-9', 'icon-sm': 'size-8' },
    },
    compoundVariants: [{ variant: 'link', className: 'h-auto px-0' }],
    defaultVariants: { variant: 'primary', size: 'sm' },
  },
)

type Props = ComponentProps<'button'> & VariantProps<typeof styles> & { asChild?: boolean; busy?: boolean }

export function Button({ className, variant, size, asChild, busy, children, disabled, ...props }: Props) {
  if (asChild) {
    return (
      <Slot.Root className={cn(styles({ variant, size }), className)} {...props}>
        {children}
      </Slot.Root>
    )
  }
  return (
    <button
      type="button"
      className={cn(styles({ variant, size }), className)}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...props}
    >
      {busy && <Loader2 className="animate-spin" aria-hidden />}
      {children}
    </button>
  )
}
