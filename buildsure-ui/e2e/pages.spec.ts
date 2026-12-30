import AxeBuilder from '@axe-core/playwright'
import { expect, get, mainSubmittal, projectId, signIn, test, type Doc } from './helpers'

const shots = process.env.SCREENSHOTS
const pages: Record<string, string> = {
  dashboard: '/', 'all-drawings': '/drawings', 'all-activity': '/activity', projects: '/projects', project: '/projects/P', 'project-documents': '/projects/P/documents', drawings: '/projects/P/drawings', specifications: '/projects/P/specifications', equipment: '/projects/P/equipment',
  'project-submittals': '/projects/P/submittals', 'project-compliance': '/projects/P/compliance', 'project-rfis': '/projects/P/rfis', activity: '/projects/P/activity',
  documents: '/documents', upload: '/upload', document: '/documents/D', submittals: '/submittals', 'submittals-board': '/submittals?view=board', 'rfis-board': '/rfis?view=board', submittal: '/submittals/S', review: '/submittals/S/review', 'review-overview': '/submittals/S/review?view=overview', 'start-review': '/reviews/new', compliance: '/compliance', queue: '/queue', rfis: '/rfis', rfi: '/rfis/R', evidence: '/evidence/V',
  revisions: '/revisions', assistant: '/assistant', search: '/search?q=airflow', reports: '/reports', team: '/team', permissions: '/permissions', settings: '/settings', profile: '/profile', missing: '/no-such-page',
  'drawing-compare': '/revisions?document=M', 'drawing-marks': '/documents/M?mark=K',
  requirements: '/projects/N/requirements', requirement: '/projects/N/requirements?item=Q', takeoff: '/projects/N/takeoff', count: '/projects/N/takeoff?item=C', estimates: '/projects/N/estimates', prices: '/projects/N/estimates?view=prices', estimate: '/projects/N/estimates/E',
  coordination: '/projects/N/coordination', issue: '/projects/N/coordination?issue=I', parts: '/projects/N/coordination?view=parts', 'report-takeoff': '/reports?type=takeoff',
}
const sizes = { light: { width: 1440, height: 900 }, dark: { width: 1440, height: 900 }, mobile: { width: 390, height: 844 }, tablet: { width: 820, height: 1180 }, wide: { width: 2560, height: 1290 } }

for (const [mode, viewport] of Object.entries(sizes)) {
  const names = Object.keys(pages)
  for (const part of [0, 1, 2]) {
    test(`every page is accessible and error free, ${mode} ${part + 1}`, async ({ page }) => {
      test.setTimeout(130_000)
      await page.setViewportSize(viewport)
      await page.emulateMedia({ colorScheme: ['dark', 'wide'].includes(mode) ? 'dark' : 'light', reducedMotion: 'reduce' })
      await signIn(page, 'admin')
      const P = await projectId(page, 'P-1042')
      const S = await mainSubmittal(page)
      const D = (await get<Doc[]>(page, `/documents?project_id=${P}`)).find((d) => d.category === 'PRODUCT_DATA')?.id ?? ''
      const M = (await get<Doc[]>(page, `/documents?project_id=${P}`)).find((d) => d.number === 'M-201')
      const K = (await get<{ id: string }[]>(page, `/markups?revision_id=${M?.latest.id}`))[0]?.id ?? ''
      const R = (await get<{ id: string }[]>(page, `/rfis?project_id=${P}`))[0]?.id ?? ''
      const V = (await get<{ findings: { evidence: { value: { id: string } }[] }[] }>(page, `/compliance/results?submittal_id=${S}`)).findings.find((f) => f.evidence.length)?.evidence[0]?.value.id ?? ''
      const N = await projectId(page, 'P-1063')
      const Q = (await get<{ id: string }[]>(page, `/requirements?project_id=${N}`))[0]?.id ?? ''
      const C = (await get<{ items: { id: string }[] }>(page, `/takeoff?project_id=${N}`)).items[0]?.id ?? ''
      const E = (await get<{ id: string }[]>(page, `/estimates?project_id=${N}`))[0]?.id ?? ''
      const I = (await get<{ issues: { id: string }[] }>(page, `/coordination?project_id=${N}`)).issues[0]?.id ?? ''
      const failures: string[] = []
      for (const name of names.filter((_, i) => i % 3 === part)) {
        await page.goto((pages[name] ?? '').replace('/P', `/${P}`).replace('/S', `/${S}`).replace('/D', `/${D}`).replace('/R', `/${R}`).replace('/V', `/${V}`).replace('=M', `=${M?.id}`).replace('/M', `/${M?.id}`).replace('=K', `=${K}`).replace('/N', `/${N}`).replace('=Q', `=${Q}`).replace('=C', `=${C}`).replace('/E', `/${E}`).replace('=I', `=${I}`))
        if (name === 'drawing-compare') await expect(page.getByRole('region', { name: 'Changes list' })).toBeVisible()
        if (!(await page.locator('main h1').first().waitFor().then(() => true, () => false))) { failures.push(`${name}: no main heading`); continue }
        await expect(page.getByRole('status', { name: /loading/i })).toHaveCount(0)
        if (['document', 'review', 'evidence'].includes(name)) await expect(page.getByRole('group', { name: 'Evidence highlights' }).locator('rect').first()).toBeVisible()
        await page.waitForLoadState('networkidle').catch(() => undefined)
        const wide = await page.evaluate(() => Math.max(...[document.documentElement, document.querySelector('main') ?? document.body].map((e) => e.scrollWidth - e.clientWidth)))
        if (wide > 0) failures.push(`${name}: page is ${wide}px too wide`)
        // Only the main area scrolls. A second scrollbar appears when the document itself is taller than the window.
        const tall = await page.evaluate(() => document.documentElement.scrollHeight - document.documentElement.clientHeight)
        if (tall > 0) failures.push(`${name}: page is ${tall}px too tall`)
        const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
        for (const v of violations) failures.push(`${name}: ${v.id}: ${v.nodes.slice(0, 2).map((n) => `${n.target.join(' ')} ${n.any[0]?.message ?? ''}`).join(' | ')}`)
        if (shots) await page.screenshot({ path: `${shots}/${name}-${mode}.png` })
      }
      expect(failures).toEqual([])
    })
  }
}

test('keyboard: skip link, command menu and collapsed sidebar', async ({ page }) => {
  await signIn(page, 'engineer')
  await page.goto('/')
  await expect(page.locator('main h1')).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
  await page.keyboard.press('Control+k')
  await page.getByRole('dialog').getByRole('combobox').fill('review queue')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL('/queue')
  await page.getByRole('button', { name: 'Collapse sidebar' }).click()
  await page.reload()
  await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Review queue' })).toBeVisible()
})

test('counts in the header and the collapsed sidebar are part of the names', async ({ page }) => {
  await signIn(page, 'admin')
  await page.route('**/api/v1/notifications', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), unread: 11 } })
  })
  await page.goto('/no-such-page')
  await page.getByRole('button', { name: 'Collapse sidebar' }).click()
  await expect(page.getByRole('button', { name: /^Notifications, / })).toContainText('9+')
  const { violations } = await new AxeBuilder({ page }).withRules(['label-content-name-mismatch']).analyze()
  expect(violations.flatMap((v) => v.nodes.map((n) => n.html))).toEqual([])
  await expect(page.getByRole('link', { name: /^Review Queue, \d+\+? waiting$/ })).toBeVisible()
  await page.getByRole('link', { name: 'Submittals', exact: true }).click()
  await expect(page.getByRole('link', { name: 'Submittals', exact: true })).toHaveCSS('background-color', 'rgb(10, 85, 245)')
  if (shots) await page.screenshot({ path: `${shots}/collapsed.png` })
})
