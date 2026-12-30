import { createBrowserRouter, isRouteErrorResponse, Link, useRouteError, type RouteObject } from 'react-router'
import { AppShell } from '@/app/layouts/app-shell'
import { Button } from '@/components/ui/button'
import { Empty, LoadingRows } from '@/components/ui/page'

function RouteError() {
  const error = useRouteError()
  const missing = isRouteErrorResponse(error) && error.status === 404
  if (!missing) console.error(error)
  return <main className="grid min-h-[60vh] place-items-center"><Empty title={missing ? 'Page not found' : 'Something went wrong on this page'} action={missing ? <Button asChild><Link to="/">Go to the dashboard</Link></Button> : <Button onClick={() => location.reload()}>Reload the page</Button>}>{missing ? 'The address may be wrong, or the page was moved.' : 'Your saved work is not affected.'}</Empty></main>
}
const NotFound = () => <Empty title={<h1>Page not found</h1>} action={<Button asChild><Link to="/">Go to the dashboard</Link></Button>} />

/** Loads a screen's code only when it is opened. */
function lazy<M extends Record<K, React.ComponentType>, K extends string>(load: () => Promise<M>, name: K) {
  return async () => ({ Component: (await load())[name] })
}
const auth = () => import('@/features/auth/auth-pages')
const documents = () => import('@/features/documents/documents-page')
const submittals = () => import('@/features/submittals/submittals-page')
const rfis = () => import('@/features/rfis/rfis-page')
const revisions = () => import('@/features/revisions/revisions-page')
const overview = () => import('@/features/projects/project-overview')
const team = () => import('@/features/team/team-page')

export const routes: RouteObject[] = [
  {
    ErrorBoundary: RouteError,
    HydrateFallback: LoadingRows,
    children: [
      { path: '/login', lazy: lazy(auth, 'LoginPage') },
      { path: '/mfa', lazy: lazy(auth, 'MfaPage') },
      { path: '/select-organization', lazy: lazy(auth, 'OrganizationPage') },
      { path: '/forgot-password', lazy: lazy(auth, 'ForgotPasswordPage') },
      { path: '/reset-password', lazy: lazy(auth, 'ResetPasswordPage') },
      {
        path: '/',
        Component: AppShell,
        children: [{
          ErrorBoundary: RouteError,
          children: [
            { index: true, lazy: lazy(() => import('@/features/dashboard/dashboard-page'), 'DashboardPage') },
            { path: 'projects', lazy: lazy(() => import('@/features/projects/projects-page'), 'ProjectsPage') },
            {
              path: 'projects/:projectId',
              lazy: lazy(() => import('@/features/projects/project-layout'), 'ProjectLayout'),
              children: [
                { index: true, lazy: lazy(overview, 'ProjectOverview') },
                { path: 'documents', lazy: lazy(documents, 'AllDocuments') },
                { path: 'drawings', lazy: lazy(documents, 'Drawings') },
                { path: 'specifications', lazy: lazy(documents, 'Specifications') },
                { path: 'requirements', lazy: lazy(() => import('@/features/requirements/requirements-page'), 'RequirementsPage') },
                { path: 'takeoff', lazy: lazy(() => import('@/features/takeoff/takeoff-page'), 'TakeoffPage') },
                { path: 'estimates', lazy: lazy(() => import('@/features/estimates/estimates-page'), 'EstimatesPage') },
                { path: 'estimates/:estimateId', lazy: lazy(() => import('@/features/estimates/estimate-page'), 'EstimatePage') },
                { path: 'coordination', lazy: lazy(() => import('@/features/coordination/coordination-page'), 'CoordinationPage') },
                { path: 'equipment', lazy: lazy(() => import('@/features/equipment/equipment-page'), 'EquipmentPage') },
                { path: 'submittals', lazy: lazy(submittals, 'ProjectSubmittals') },
                { path: 'compliance', lazy: lazy(submittals, 'ProjectCompliance') },
                { path: 'rfis', lazy: lazy(rfis, 'ProjectRfis') },
                { path: 'revisions', lazy: lazy(revisions, 'RevisionCompare') },
                { path: 'activity', lazy: lazy(overview, 'ActivityPage') },
              ],
            },
            { path: 'documents', lazy: lazy(documents, 'DocumentsPage') },
            { path: 'drawings', lazy: lazy(documents, 'DrawingsPage') },
            { path: 'activity', lazy: lazy(overview, 'AllActivity') },
            { path: 'upload', lazy: lazy(() => import('@/features/documents/upload-page'), 'UploadPage') },
            { path: 'documents/:documentId', lazy: lazy(() => import('@/features/documents/document-page'), 'DocumentPage') },
            { path: 'submittals', lazy: lazy(submittals, 'SubmittalsPage') },
            { path: 'reviews/new', lazy: lazy(() => import('@/features/submittals/start-review-page'), 'StartReviewPage') },
            { path: 'submittals/:submittalId', lazy: lazy(() => import('@/features/submittals/submittal-page'), 'SubmittalPage') },
            { path: 'submittals/:submittalId/review', lazy: lazy(() => import('@/features/compliance/review-page'), 'ReviewPage') },
            { path: 'compliance', lazy: lazy(submittals, 'CompliancePage') },
            { path: 'evidence/:valueId', lazy: lazy(() => import('@/features/evidence/evidence-page'), 'EvidencePage') },
            { path: 'queue', lazy: lazy(() => import('@/features/review-queue/queue-page'), 'QueuePage') },
            { path: 'rfis', lazy: lazy(rfis, 'RfisPage') },
            { path: 'rfis/:rfiId', lazy: lazy(() => import('@/features/rfis/rfi-page'), 'RfiPage') },
            { path: 'revisions', lazy: lazy(revisions, 'RevisionsPage') },
            { path: 'assistant', lazy: lazy(() => import('@/features/ai-assistant/assistant-page'), 'AssistantPage') },
            { path: 'search', lazy: lazy(() => import('@/features/search/search-page'), 'SearchPage') },
            { path: 'reports', lazy: lazy(() => import('@/features/reports/reports-page'), 'ReportsPage') },
            { path: 'team', lazy: lazy(team, 'TeamPage') },
            { path: 'permissions', lazy: lazy(team, 'PermissionsPage') },
            { path: 'settings', lazy: lazy(() => import('@/features/settings/settings-page'), 'SettingsPage') },
            { path: 'profile', lazy: lazy(() => import('@/features/settings/profile-page'), 'ProfilePage') },
            { path: '*', Component: NotFound },
          ],
        }],
      },
    ],
  },
]
export const createRouter = () => createBrowserRouter(routes)
