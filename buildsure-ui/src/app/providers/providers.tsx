import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useEffect, useState, type ReactNode } from 'react'
import { Toaster } from 'sonner'
import { TooltipProvider } from '@/components/ui/overlay'
import { ApiError } from '@/services/api'
import { applyTheme, useUi } from '@/stores/ui'

export const makeQueryClient = () => new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      // Retrying cannot fix a refusal; only unreachable or failing servers are worth another try.
      retry: (count, error) => count < 2 && error instanceof ApiError && (error.status === 0 || error.status >= 500),
    },
  },
})

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(makeQueryClient)
  const theme = useUi((s) => s.theme)
  useEffect(() => {
    applyTheme(theme)
    const media = matchMedia('(prefers-color-scheme: dark)')
    const follow = () => applyTheme(theme)
    media.addEventListener('change', follow)
    return () => media.removeEventListener('change', follow)
  }, [theme])
  return (
    <QueryClientProvider client={client}>
      <TooltipProvider delayDuration={300}>
        {children}
        <Toaster theme={theme} position="bottom-right" richColors closeButton />
      </TooltipProvider>
    </QueryClientProvider>
  )
}
