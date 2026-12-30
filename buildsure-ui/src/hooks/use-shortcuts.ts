import { useEffect, useRef } from 'react'
import { useUi } from '@/stores/ui'

/** Single-key shortcuts. They stay quiet while someone types or a dialog is open, and people can turn them off. */
export function useShortcuts(keys: Record<string, () => void>, enabled = true) {
  const on = useUi((s) => s.shortcuts)
  const current = useRef(keys)
  useEffect(() => { current.current = keys })
  useEffect(() => {
    if (!enabled || !on) return
    const listen = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      if (event.ctrlKey || event.metaKey || event.altKey || event.repeat || event.defaultPrevented) return
      if (target?.closest?.('input, textarea, select, [contenteditable], [role=dialog], [role=menu]') || document.querySelector('[role=dialog]')) return
      const run = current.current[event.key.toLowerCase()]
      if (run) { event.preventDefault(); run() }
    }
    window.addEventListener('keydown', listen)
    return () => window.removeEventListener('keydown', listen)
  }, [enabled, on])
}
