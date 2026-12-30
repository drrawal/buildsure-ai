import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { formatDate } from '@/utils/format'

/** A small line without axes. The number beside it carries the meaning. */
export function Sparkline({ values, color, className }: { values: number[]; color: string; className?: string }) {
  const top = Math.max(1, ...values)
  const points = values.map((v, i) => [(i / Math.max(1, values.length - 1)) * 100, 33 - (v / top) * 28] as const)
  const line = points.map(([x, y], i) => {
    const before = points[i - 1]
    return before ? `C${(before[0] + x) / 2},${before[1]} ${(before[0] + x) / 2},${y} ${x},${y}` : `M${x},${y}`
  }).join('')
  return (
    <svg viewBox="0 0 100 36" preserveAspectRatio="none" className={className} aria-hidden>
      <path d={`${line}V36H0Z`} fill={color} opacity="0.16" />
      <path d={line} fill="none" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

export interface Line<K extends string> { key: K; label: string; color: string }
type Row<K extends string> = { day: string } & Record<K, number>

const short = (day: string) => formatDate(day).replace(/,? \d{4}$/, '')

/** Daily totals, one area for each line. The same figures are in a table for screen readers. */
export function TrendChart<K extends string>({ title, rows, lines }: { title: string; rows: Row<K>[]; lines: Line<K>[] }) {
  const last = rows.length - 1
  const ticks = [...new Set([0, 0.25, 0.5, 0.75, 1].map((f) => rows[Math.round(f * last)]?.day ?? ''))]
  return (
    <figure className="flex min-h-0 flex-1 flex-col">
      <figcaption className="sr-only">{title}</figcaption>
      <div className="min-h-112 flex-1" aria-hidden>
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 600, height: 190 }}>
          <AreaChart data={rows} margin={{ top: 6, right: 22, bottom: 0, left: -26 }} accessibilityLayer={false}>
            <defs>{lines.map((l) => <linearGradient key={l.key} id={`trend-${l.key}`} x1="0" y1="0" x2="0" y2="1"><stop stopColor={l.color} stopOpacity="0.28" /><stop offset="1" stopColor={l.color} stopOpacity="0.04" /></linearGradient>)}</defs>
            <CartesianGrid stroke="var(--c-line)" />
            <XAxis dataKey="day" ticks={ticks} interval={0} tickFormatter={short} tick={{ fontSize: 12, fill: 'var(--c-ink)' }} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} />
            <YAxis allowDecimals={false} domain={[0, 'auto']} tick={{ fontSize: 12, fill: 'var(--c-ink)' }} tickLine={false} axisLine={false} />
            <Tooltip content={({ active, payload }) => {
              const row = payload?.[0]?.payload as Row<K> | undefined
              return active && row ? (
                <div className="plain rounded-lg border bg-surface px-3 py-2 text-xs shadow-md">
                  <div className="text-ink-soft">{formatDate(row.day)}</div>
                  {lines.map((l) => <div key={l.key} className="flex items-center gap-2"><span className="size-2 rounded-full" style={{ background: l.color }} />{l.label}<span className="ml-auto pl-3 font-semibold tabular-nums">{row[l.key]}</span></div>)}
                </div>
              ) : null
            }} />
            {lines.map((l, i) => (
              <Area key={l.key} type="monotone" dataKey={l.key} stroke={l.color} strokeWidth={lines.slice(i + 1).some((other) => rows.every((r) => r[other.key] === r[l.key])) ? 6 : 2.25} fill={`url(#trend-${l.key})`} isAnimationActive={false}
                dot={({ cx, cy, payload, index }: { cx?: number; cy?: number; payload?: Row<K>; index?: number }) => ticks.includes(payload?.day ?? '') ? <circle key={index} cx={cx} cy={cy} r="3.5" fill={l.color} /> : <g key={index} />} />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </div>
      <table className="sr-only">
        <caption>{title}</caption>
        <thead><tr><th>Day</th>{lines.map((l) => <th key={l.key}>{l.label}</th>)}</tr></thead>
        <tbody>{rows.filter((r) => ticks.includes(r.day)).map((r) => <tr key={r.day}><td>{formatDate(r.day)}</td>{lines.map((l) => <td key={l.key}>{r[l.key]}</td>)}</tr>)}</tbody>
      </table>
    </figure>
  )
}

/** A ring split into shares of 100. */
export function Ring({ parts, children, className }: { parts: { share: number; color: string }[]; children: string; className?: string }) {
  const ends = parts.map((_, i) => parts.slice(0, i).reduce((sum, p) => sum + p.share, 0))
  return (
    <span className={className}>
      <svg viewBox="0 0 100 100" className="size-full -rotate-90" aria-hidden>
        <circle cx="50" cy="50" r="43" fill="none" stroke="var(--c-line)" strokeWidth="9" />
        {parts.map((p, i) => p.share > 0 && <circle key={i} cx="50" cy="50" r="43" fill="none" stroke={p.color} strokeWidth="9" pathLength="100" strokeDasharray={`${Math.max(0.5, p.share - (p.share < 100 ? 1.2 : 0))} 100`} strokeDashoffset={-(ends[i] ?? 0)} />)}
      </svg>
      <span className="absolute inset-0 grid place-items-center text-[calc(15.5*var(--c))] font-bold tracking-tight tabular-nums">{children}</span>
    </span>
  )
}
