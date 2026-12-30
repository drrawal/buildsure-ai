import { test as base, expect, type Page } from '@playwright/test'

export const PASSWORD = 'demo-password-2026'
export type Who = 'admin' | 'manager' | 'engineer' | 'reviewer' | 'contractor' | 'viewer'

/** Fails a test when the page logs an error or throws, unless the test expects a refused request. */
export const test = base.extend<{ problems: string[] }>({
  problems: [async ({ page }, use) => {
    const problems: string[] = []
    page.on('pageerror', (e) => problems.push(e.message))
    page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) problems.push(m.text()) })
    page.on('response', (r) => { if (r.status() >= 500) problems.push(`${r.status()} ${r.url()}`) })
    await use(problems)
    expect(problems).toEqual([])
  }, { auto: true }],
})
export { expect }

export async function signIn(page: Page, who: Who) {
  const response = await page.request.post('/api/v1/auth/login', { headers: { origin: 'http://localhost:5174' }, data: { email: `${who}@demo.buildsure.example`, password: PASSWORD } })
  expect(response.ok()).toBe(true)
}

export async function get<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(`/api/v1${path}`)
  expect(response.ok(), path).toBe(true)
  return (await response.json()) as T
}
export interface Project { id: string; number: string }
export interface Doc { id: string; title: string; number: string; category: string; latest: { id: string; label: string } }
export interface Submittal { id: string; project_id: string; number: string }
export const projectId = async (page: Page, number: string) => (await get<Project[]>(page, '/projects')).find((p) => p.number === number)?.id ?? ''
export const mainSubmittal = async (page: Page) => {
  const project = await projectId(page, 'P-1042')
  return (await get<Submittal[]>(page, `/submittals?project_id=${project}`)).find((s) => s.number === '23-7413-001')?.id ?? ''
}
