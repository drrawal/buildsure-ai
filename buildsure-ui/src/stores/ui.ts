import { create } from 'zustand'
import { persist } from 'zustand/middleware'

type Theme = 'light' | 'dark' | 'system'

interface UiState {
  theme: Theme
  sidebarCollapsed: boolean
  projectId: string | null
  /** Single-key shortcuts in the review workspace. */
  shortcuts: boolean
  setTheme: (theme: Theme) => void
  toggleSidebar: () => void
  /** The panel beside a document stays next to the page; otherwise it floats over it. */
  panelPinned: boolean
  togglePin: () => void
  setProject: (id: string | null) => void
  setShortcuts: (on: boolean) => void
}

export function applyTheme(theme: Theme) {
  const dark = theme === 'dark' || (theme === 'system' && matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', dark)
}

export const useUi = create<UiState>()(
  persist(
    (set) => ({
      theme: 'system',
      sidebarCollapsed: false,
      projectId: null,
      shortcuts: true,
      setTheme: (theme) => {
        applyTheme(theme)
        set({ theme })
      },
      panelPinned: true,
      togglePin: () => set((s) => ({ panelPinned: !s.panelPinned })),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setProject: (projectId) => set({ projectId }),
      setShortcuts: (shortcuts) => set({ shortcuts }),
    }),
    { name: 'buildsure-ui' },
  ),
)
