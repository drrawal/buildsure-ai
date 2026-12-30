import { cn } from '@/utils/cn'

/** Finished work out of the total, always with the numbers. */
export function ProgressBar({ label, done, total, className }: { label: string; done: number; total: number; className?: string }) {
  if (!total) return <span className="text-xs text-ink-soft">Nothing to decide</span>
  return (
    <div className={cn('text-xs text-ink-soft', className)}>
      <span className="flex justify-between gap-2"><span>{label}</span><span className="font-medium text-ink tabular-nums">{done} of {total}</span></span>
      <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted">
        <div className={cn('h-full rounded-full transition-[width]', done === total ? 'bg-success' : 'bg-primary')} style={{ width: `${(100 * done) / total}%` }} />
      </div>
    </div>
  )
}
