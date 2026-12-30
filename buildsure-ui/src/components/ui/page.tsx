import { AlertTriangle, ChevronRight, Inbox, type LucideIcon } from 'lucide-react'
import { Tabs as RadixTabs } from 'radix-ui'
import { Fragment, type ComponentProps, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { ApiError } from '@/services/api'
import { cn } from '@/utils/cn'
import { initials } from '@/utils/format'
import { Button } from './button'

export const Card = ({ className, ...props }: ComponentProps<'section'>) => (
  <section className={cn('rounded-xl border bg-surface shadow-card', className)} {...props} />
)

export function CardHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1 px-5 pt-4 pb-2">
      <div>
        <h2 className="text-base font-semibold tracking-tight">{title}</h2>
        {description && <p className="mt-0.5 text-sm text-ink-soft">{description}</p>}
      </div>
      {actions}
    </div>
  )
}

export function Breadcrumbs({ items }: { items: { label: string; to?: string }[] }) {
  return (
    <nav aria-label="Breadcrumb">
      <ol className="flex flex-wrap items-center gap-1 text-sm text-ink-soft">
        {items.map((item, i) => (
          <Fragment key={i}>
            {i > 0 && <ChevronRight className="size-3.5" aria-hidden />}
            <li aria-current={i === items.length - 1 ? 'page' : undefined}>
              {item.to ? <Link to={item.to} className="hover:text-ink hover:underline">{item.label}</Link> : item.label}
            </li>
          </Fragment>
        ))}
      </ol>
    </nav>
  )
}

interface PageHeaderProps {
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
  crumbs?: { label: string; to?: string }[]
}
export function PageHeader({ title, description, actions, crumbs }: PageHeaderProps) {
  return (
    <header className="mb-7 space-y-2">
      {crumbs && <Breadcrumbs items={crumbs} />}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight sm:text-[28px] sm:leading-9">{title}</h1>
          {description && <div className="mt-1 max-w-3xl text-[15px] text-ink-soft">{description}</div>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
    </header>
  )
}

interface EmptyProps {
  icon?: LucideIcon
  title: ReactNode
  children?: ReactNode
  action?: ReactNode
}
export function Empty({ icon: Icon = Inbox, title, children, action }: EmptyProps) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      <Icon className="size-9 text-primary-text" strokeWidth={1.5} aria-hidden />
      <div className="mt-3 text-base font-semibold">{title}</div>
      {children && <p className="mt-1 max-w-md text-sm text-ink-soft">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function ErrorState({ error, retry }: { error: ApiError; retry?: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-center px-6 py-12 text-center">
      <AlertTriangle className="size-7 text-danger-text" strokeWidth={1.5} aria-hidden />
      <p className="mt-3 font-medium">{error.status === 404 ? 'Not found' : 'This could not be loaded'}</p>
      <p className="mt-1 max-w-md text-sm text-ink-soft">{error.message}</p>
      {retry && (
        <Button variant="secondary" className="mt-4" onClick={retry}>
          Try again
        </Button>
      )}
    </div>
  )
}

export const Skeleton = ({ className }: { className?: string }) => (
  <div className={cn('animate-pulse rounded-md bg-muted', className)} aria-hidden />
)
export function LoadingRows({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-3 p-5" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className="h-9" />)}
    </div>
  )
}

interface QueryLike<T> { data: T | undefined; error: ApiError | null; refetch: () => unknown }
/** One place that decides between loading, error and content. */
export function Loaded<T>({ query, children, rows }: { query: QueryLike<T>; children: (data: T) => ReactNode; rows?: number }) {
  if (query.data !== undefined) return <>{children(query.data)}</>
  if (query.error) return <ErrorState error={query.error} retry={() => void query.refetch()} />
  return <LoadingRows rows={rows} />
}

export const Tabs = RadixTabs.Root
export const TabPanel = RadixTabs.Content
export function TabList({ items, label }: { items: { value: string; label: string }[]; label: string }) {
  return (
    <RadixTabs.List aria-label={label} className="mb-6 flex gap-1 overflow-x-auto border-b">
      {items.map((item) => (
        <RadixTabs.Trigger
          key={item.value}
          value={item.value}
          className="-mb-px border-b-2 border-transparent px-2.5 py-2 text-sm font-medium whitespace-nowrap text-ink-soft hover:text-ink data-[state=active]:border-primary data-[state=active]:text-ink"
        >
          {item.label}
        </RadixTabs.Trigger>
      ))}
    </RadixTabs.List>
  )
}

const tones = {
  neutral: 'bg-muted text-ink-soft',
  info: 'bg-primary-soft text-primary-text',
  success: 'bg-success-soft text-success-text',
  danger: 'bg-danger-soft text-danger-text',
  warning: 'bg-warning-soft text-warning-text',
  ai: 'bg-ai-soft text-ai-text',
}
export type Tone = keyof typeof tones
export function Badge({ tone = 'neutral', icon: Icon, children, className }: { tone?: Tone; icon?: LucideIcon; children: ReactNode; className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap', tones[tone], className)}>
      {Icon && <Icon className="size-3.5" aria-hidden />}
      {children}
    </span>
  )
}

export function Notice({ tone = 'info', icon: Icon = AlertTriangle, children, actions }: { tone?: Tone; icon?: LucideIcon; children: ReactNode; actions?: ReactNode }) {
  return (
    <div className={cn('flex flex-wrap items-center gap-3 rounded-lg px-4 py-3 text-sm', tones[tone])}>
      <Icon className="size-4 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1">{children}</div>
      {actions}
    </div>
  )
}

export function Person({ user, empty = 'Unassigned' }: { user: { name: string } | null | undefined; empty?: string }) {
  if (!user) return <span className="text-ink-soft">{empty}</span>
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span className="grid size-6 place-items-center rounded-full bg-primary-soft text-[10px] font-semibold text-primary-text" aria-hidden>
        {initials(user.name)}
      </span>
      {user.name}
    </span>
  )
}

export function Details({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[minmax(7rem,auto)_1fr] gap-x-6 gap-y-2.5 text-sm">
      {items.map(([label, value]) => (
        <Fragment key={label}>
          <dt className="text-ink-soft">{label}</dt>
          <dd className="min-w-0 break-words">{value || '—'}</dd>
        </Fragment>
      ))}
    </dl>
  )
}
