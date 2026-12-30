import { expect, mainSubmittal, signIn, test } from './helpers'

const origin = 'http://localhost:5174'

test('work done elsewhere appears without a reload', async ({ page }) => {
  await signIn(page, 'admin')
  await page.goto('/projects')
  await expect(page.locator('main h1')).toBeVisible()
  const name = `Live project ${Date.now()}`
  await expect(page.getByText(name)).toHaveCount(0)
  // Sent past the page, like the work of another person.
  const added = await page.request.post('/api/v1/projects', { headers: { origin }, data: { name, number: `L-${Date.now()}`, type: 'OTHER' } })
  expect(added.ok(), await added.text()).toBe(true)
  await expect(page.getByText(name).first()).toBeVisible()
})

test('a lost connection keeps the review and what was typed, then recovers', async ({ page }) => {
  await signIn(page, 'reviewer')
  await page.goto(`/submittals/${await mainSubmittal(page)}/review`)
  const box = page.getByRole('textbox', { name: 'Decision comment' })
  await box.fill('Half written')
  await page.route('**/api/v1/**', (r) => r.abort())
  await expect(page.getByText('System Offline')).toBeVisible({ timeout: 20_000 })
  await expect(box).toHaveValue('Half written')
  await page.unroute('**/api/v1/**')
  await expect(page.getByText('System Online')).toBeVisible({ timeout: 20_000 })
  await expect(box).toHaveValue('Half written')
})

test('search suggestions come from the submittals', async ({ page }) => {
  await signIn(page, 'engineer')
  await page.goto('/search')
  const list = page.getByRole('main').getByRole('listitem')
  await list.first().getByRole('button').click()
  await expect(page).toHaveURL(/\?q=/)
  await expect(page.getByRole('heading', { name: /Document pages/ })).toBeVisible()
})
