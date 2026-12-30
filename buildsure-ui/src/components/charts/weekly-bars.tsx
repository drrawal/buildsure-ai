import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { formatDate, plural } from '@/utils/format'

interface WeeklyProps { title: string; unit: string; data: { week_start: string; value: number }[] }
export function WeeklyBars({ title, unit, data }: WeeklyProps) {
  const total = data.reduce((sum, d) => sum + d.value, 0)
  return (
    <figure>
      <figcaption className="mb-3 text-sm">
        <span className="font-medium">{title}</span>
        <span className="ml-2 text-ink-soft">{total} in 8 weeks</span>
      </figcaption>
      <div className="h-36" aria-hidden>
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 320, height: 144 }}>
          <BarChart data={data} margin={{ top: 4, right: 0, bottom: 0, left: -28 }} accessibilityLayer={false}>
            <CartesianGrid vertical={false} stroke="var(--c-line)" />
            <XAxis dataKey="week_start" tickFormatter={(v: string) => formatDate(v).replace(/,? \d{4}$/, '')} tick={{ fontSize: 11, fill: 'var(--c-ink-soft)' }} tickLine={false} axisLine={{ stroke: 'var(--c-line)' }} interval="preserveStartEnd" minTickGap={16} />
            <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--c-ink-soft)' }} tickLine={false} axisLine={false} />
            <Tooltip
              cursor={{ fill: 'var(--c-muted)' }}
              content={({ active, payload }) => {
                const row = payload?.[0]?.payload as WeeklyProps['data'][number] | undefined
                return active && row ? (
                  <div className="rounded-md border bg-surface px-2.5 py-1.5 text-xs shadow-md">
                    <div className="text-ink-soft">Week of {formatDate(row.week_start)}</div>
                    <div className="font-medium">{plural(row.value, unit)}</div>
                  </div>
                ) : null
              }}
            />
            <Bar dataKey="value" fill="var(--c-primary)" radius={[4, 4, 0, 0]} maxBarSize={22} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <table className="sr-only">
        <caption>{title}</caption>
        <thead><tr><th>Week of</th><th>Count</th></tr></thead>
        <tbody>{data.map((d) => <tr key={d.week_start}><td>{formatDate(d.week_start)}</td><td>{d.value}</td></tr>)}</tbody>
      </table>
    </figure>
  )
}
