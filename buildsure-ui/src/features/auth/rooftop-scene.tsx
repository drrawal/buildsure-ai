import { Check, Flame, Snowflake, Weight, Wind, type LucideIcon } from 'lucide-react'
import { useState } from 'react'
import day from '@/assets/rooftop-day.webp'
import night from '@/assets/rooftop-night.webp'
import { cn } from '@/utils/cn'

const ellipse = (x: number, y: number, rx: number, ry: number) => `M${x - rx},${y}a${rx},${ry} 0 1 0 ${2 * rx},0a${rx},${ry} 0 1 0 ${-2 * rx},0Z`

interface Callout { label: string; value: string; required: string; icon: LucideIcon; tint: string; place: string; line: string; dot: [number, number]; part: string }
/** Values of unit RTU-4 in the demo project. Lines, dots and parts use the pixel positions of the design picture. */
export const callouts: Callout[] = [
  { label: 'Total Cooling', value: '109.0 MBH', required: '108.0 MBH', icon: Snowflake, tint: 'text-[#0b6bf2] dark:text-sky-300', place: 'top-[30.1%] right-[5.2%] max-[1100px]:hidden', line: 'M1010,276L970,341', dot: [970, 341], part: `${ellipse(853, 334.5, 50, 11)}${ellipse(938.5, 352.5, 55, 12.5)}M789,367L903.5,392V505L789,470ZM942.5,390L1051.5,365V467L942.5,505Z` },
  { label: 'Supply Airflow', value: '3,050 CFM', required: '3,000 CFM', icon: Wind, tint: 'text-[#0b6bf2] dark:text-sky-300', place: 'top-[53.1%] right-[52%] [@media(max-aspect-ratio:3/2)]:hidden', line: 'M660,387H711', dot: [711, 387], part: 'M691,347.5L731.5,355V446L691,437.5Z' },
  { label: 'Heating Output', value: '122 MBH', required: '120 MBH', icon: Flame, tint: 'fill-[#ef3b24] text-[#ef3b24]', place: 'top-[69.1%] right-[46.9%]', line: 'M712,488L753,449', dot: [753, 449], part: 'M738.5,356L778,364V465L738.5,452Z' },
  { label: 'Operating Weight', value: '1,470 lb', required: '1,500 lb', icon: Weight, tint: 'fill-current [&>circle]:fill-white text-[#0b57e3] dark:text-sky-300', place: 'top-[71.1%] right-[1.8%]', line: 'M1025,507H989', dot: [989, 507], part: 'M696,442.5L922.5,525L1016,492.5V510L922.5,542.5L696,456Z' },
]

/** The picture covers 955 by 648 pixels of the design, starting at 212, 12. It stays fixed to the lower right corner. */
export function RooftopScene({ playing }: { playing: string | null }) {
  const [hovered, setHovered] = useState<string | null>(null)
  const active = hovered ?? playing
  return (
    <div className="picture absolute bottom-0 max-lg:left-0 lg:right-0">
      <img src={day} alt="" className="absolute inset-0 size-full dark:hidden" />
      <img src={night} alt="" className="absolute inset-0 hidden size-full dark:block" />
      <figure className="hidden lg:block">
        <figcaption className="sr-only">A rooftop unit with sample checks from the demo project.</figcaption>
        <svg viewBox="212 12 955 648" className="absolute inset-0 size-full" aria-hidden>
          {callouts.map((c, i) => (
            <g key={c.label} className={cn(c.label === 'Supply Airflow' && '[@media(max-aspect-ratio:3/2)]:hidden', c.label === 'Total Cooling' && 'max-[1100px]:hidden')}>
              <path d={c.part} fill="#0b6bf2" fillOpacity="0.4" stroke="#fff" strokeWidth="1.5" className={cn('transition-opacity duration-200', active === c.label ? 'opacity-100' : 'opacity-0')} />
              <g className="leader" style={{ animationDelay: `${200 + i * 120}ms` }}><path d={c.line} stroke="#fff" strokeWidth="2" /><circle cx={c.dot[0]} cy={c.dot[1]} r="5" fill="#fff" /></g>
            </g>
          ))}
        </svg>
        {callouts.map(({ label, value, required, icon: Icon, tint, place }) => (
          <div key={label} onPointerEnter={() => setHovered(label)} onPointerLeave={() => setHovered(null)} className={cn('absolute flex w-max gap-12 rounded-[calc(9*var(--c))] bg-white/95 py-10 pr-14 pl-13 text-[#0b1437] shadow-[0_8px_24px_-8px_rgb(10_25_70/0.45)] outline-2 outline-transparent transition-[outline-color] duration-200 dark:bg-[#0d1838]/95 dark:text-white', place, active === label && 'outline-[#0b6bf2]')}>
            <Icon className={cn('mt-6 size-24 shrink-0', tint)} strokeWidth={2.25} aria-hidden />
            <div>
              <p className="text-[max(11px,calc(10.5*var(--c)))] leading-[1.3] font-medium">{label}</p>
              <p className="text-[max(15px,calc(16*var(--c)))] leading-[1.35] font-bold tracking-tight tabular-nums">{value}</p>
              <p className="-ml-10 flex items-center gap-2 text-[max(11px,calc(9.5*var(--c)))] leading-[1.5]"><Check className="size-10 text-[#16a34a] dark:text-green-400" strokeWidth={3.5} aria-hidden />Required {required}</p>
            </div>
          </div>
        ))}
      </figure>
    </div>
  )
}
