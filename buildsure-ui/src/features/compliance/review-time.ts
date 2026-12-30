import { useEffect } from 'react'
import { api, unwrap } from '@/services/api'

const STEP = 15
const IDLE = 60_000

/** Reports active seconds, so a pilot can show whether reviews get faster. Hidden tabs and idle people do not count. */
export function useReviewTime(submittalId: string, enabled: boolean) {
  useEffect(() => {
    if (!enabled) return
    let last = Date.now()
    const active = () => { last = Date.now() }
    const events = ['pointermove', 'keydown', 'wheel', 'touchstart'] as const
    for (const event of events) window.addEventListener(event, active, { passive: true })
    const timer = setInterval(() => {
      if (document.visibilityState !== 'visible' || Date.now() - last > IDLE) return
      // A lost measurement must never interrupt a review.
      unwrap(api.POST('/api/v1/submittals/{submittal_id}/review-time', { params: { path: { submittal_id: submittalId } }, body: { seconds: STEP } })).catch(() => undefined)
    }, STEP * 1000)
    return () => {
      clearInterval(timer)
      for (const event of events) window.removeEventListener(event, active)
    }
  }, [submittalId, enabled])
}
