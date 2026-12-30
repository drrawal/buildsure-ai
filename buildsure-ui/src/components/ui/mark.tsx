import { cn } from '@/utils/cn'

/** A hexagonal building with the letters B, I, L and D on its two faces. */
export const Mark = ({ className }: { className?: string }) => (
  <svg viewBox="0 0 50 56" className={cn('shrink-0', className)} aria-hidden>
    <defs>
      <linearGradient id="mark-left" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#38a0ff" /><stop offset="1" stopColor="#0b57e3" /></linearGradient>
      <linearGradient id="mark-right" x1="0" y1="0" x2="1" y2="0"><stop stopColor="#0a1f5c" /><stop offset="1" stopColor="#0b4fd6" /></linearGradient>
    </defs>
    <path d="M0 14.500L26 0v56L0 41.500z" fill="url(#mark-left)" /><path d="M28.500 0L50 14.500v27L28.500 56z" fill="url(#mark-right)" />
    <g fill="none" stroke="#fff" strokeWidth="2.6" strokeLinejoin="round">
      <path d="M4.500 38.500V19.500l7-3.700v8l-3.500 3.200 3.500 1.500v12.500z" /><path d="M18.500 12v33" strokeWidth="3.400" /><path d="M33 11v33.500l5-3" /><path d="M42 17.500v20.500l4-2.500V20z" />
    </g>
  </svg>
)
