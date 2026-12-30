import {
  BarChart3, Bot, Building2, ClipboardCheck, CloudUpload, DraftingCompass, FileStack, FileText, GitCompareArrows, House, ListChecks,
  MessageSquareText, Plus, Search, Settings, ShieldCheck, Users, type LucideIcon,
} from 'lucide-react'

export interface NavItem { label: string; to: string; icon: LucideIcon; permission?: string }

/** The main thing people come to do. Shown on the dashboard and in the command menu. */
export const startReview: NavItem = { label: 'Start a new review', to: '/reviews/new', icon: Plus, permission: 'submittal.edit' }

export const navigation: { title?: string; items: NavItem[] }[] = [
  {
    items: [
      { label: 'Dashboard', to: '/', icon: House },
      { label: 'Projects', to: '/projects', icon: Building2 },
      { label: 'Documents', to: '/documents', icon: FileText },
      { label: 'Drawings', to: '/drawings', icon: DraftingCompass },
      { label: 'Submittals', to: '/submittals', icon: FileStack },
      { label: 'RFI Management', to: '/rfis', icon: MessageSquareText },
      { label: 'Compliance Reviews', to: '/compliance', icon: ClipboardCheck },
      { label: 'Review Queue', to: '/queue', icon: ListChecks },
      { label: 'Reports & Analytics', to: '/reports', icon: BarChart3 },
      { label: 'AI Assistant', to: '/assistant', icon: Bot },
    ],
  },
  {
    title: 'Administration',
    items: [
      { label: 'Team Members', to: '/team', icon: Users, permission: 'team.manage' },
      { label: 'Permissions', to: '/permissions', icon: ShieldCheck },
      { label: 'Settings', to: '/settings', icon: Settings },
    ],
  },
]

/** Pages reached from the dashboard and the command menu instead of the sidebar. */
export const morePages: NavItem[] = [
  { label: 'Upload Documents', to: '/upload', icon: CloudUpload, permission: 'document.upload' },
  { label: 'Revision Intelligence', to: '/revisions', icon: GitCompareArrows },
  { label: 'Search Intelligence', to: '/search', icon: Search },
]
