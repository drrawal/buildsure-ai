import { expect, get, projectId, signIn, test, type Doc } from './helpers'

const pdf = (name: string, buffer: Buffer) => ({ name, mimeType: 'application/pdf', buffer })

test('a failed upload can be retried, a new revision is recognised and a known file is not sent again', async ({ page }) => {
  test.setTimeout(90_000)
  await signIn(page, 'admin')
  // A project of its own, so that no other test sees these documents.
  const created = await page.request.post('/api/v1/projects', { headers: { origin: 'http://localhost:5174' }, data: { number: 'UP-1', name: 'Upload test', type: 'HEALTHCARE' } })
  expect(created.ok(), await created.text()).toBe(true)
  const { id: project } = (await created.json()) as { id: string }
  const source = await get<Doc[]>(page, `/documents?project_id=${await projectId(page, 'P-1057')}`)
  const file = async (category: string) => {
    const doc = source.find((d) => d.category === category)
    return (await page.request.get(`/api/v1/documents/${doc?.id}/file?revision_id=${doc?.latest.id}`)).body()
  }
  const [schedule, catalog] = [await file('SCHEDULE'), await file('PRODUCT_DATA')]

  await page.goto(`/upload?project=${project}`)
  const choose = page.getByLabel('Choose PDF files')
  await choose.setInputFiles([pdf('M-700 Schedule.pdf', schedule)])
  await page.route('**/api/v1/documents', (r) => r.abort(), { times: 1 })
  await page.getByRole('button', { name: 'Upload', exact: true }).click()
  await page.getByRole('button', { name: 'Retry: M-700 Schedule.pdf' }).click()
  await expect(page.getByRole('link', { name: 'Open M-700 Schedule.pdf' })).toBeVisible({ timeout: 40_000 })
  await page.getByRole('button', { name: 'Clear uploaded' }).click()

  // The same file again is only pointed to.
  await choose.setInputFiles([pdf('another name.pdf', schedule)])
  await expect(page.getByText(/will not be uploaded again/)).toBeVisible()
  await page.getByRole('button', { name: 'Remove another name.pdf' }).click()

  // The bytes after the end of a PDF make it a different file with the same pages.
  await choose.setInputFiles([pdf('M-700 Schedule rev 1.pdf', Buffer.concat([schedule, Buffer.from('\n% changed\n')]))])
  const upload = page.getByRole('button', { name: 'Upload', exact: true })
  await expect(upload).toBeDisabled()
  await page.getByRole('button', { name: 'Add as new revision' }).click()
  await upload.click()
  await expect(page.getByText('1 uploaded')).toBeVisible()
  await expect.poll(async () => (await get<(Doc & { revision_count: number })[]>(page, `/documents?project_id=${project}`)).map((d) => d.revision_count)).toEqual([2])

  // With the product data added, the review starts with the project's own schedule.
  await page.getByRole('button', { name: 'Clear uploaded' }).click()
  await choose.setInputFiles([pdf('Catalog.pdf', catalog)])
  await page.getByRole('checkbox', { name: /Start a review/ }).check()
  await expect(page.getByText(/Also used from this project: M-700 Schedule, rev 1/)).toBeVisible()
  await page.getByRole('button', { name: 'Upload and start review' }).click()
  await expect(page.getByText('Enter a submittal number.')).toBeVisible()
  await page.getByLabel(/^Submittal number/).fill('UP-1')
  await page.getByRole('button', { name: 'Upload and start review' }).click()
  await expect(page).toHaveURL(/\/submittals\/[^/]+\/review/, { timeout: 60_000 })
})

test('what needs attention is listed with the button that deals with it', async ({ page }) => {
  await signIn(page, 'admin')
  const documents = await get<(Doc & { latest: object })[]>(page, '/documents')
  const [first, second] = documents
  // Failures cannot be made to order, so the answer is changed on its way to the page.
  await page.route('**/api/v1/documents', async (r) => r.fulfill({ json: documents.map((d) => ({ ...d, latest: { ...d.latest, ...(d === first ? { status: 'FAILED', status_detail: 'The file is damaged.' } : d === second ? { status: 'NEEDS_REVIEW', status_detail: '2 values could not be verified' } : { status: 'READY' }) } })) }))
  let retried = ''
  await page.route('**/reprocess', (r) => { retried = r.request().url(); return r.fulfill({ json: first?.latest }) })
  await page.goto('/upload')
  const list = page.getByRole('list', { name: 'Needs attention' })
  await expect(list.getByRole('listitem').first()).toContainText('The file is damaged.')
  await list.getByRole('button', { name: `Retry ${first?.title}` }).click()
  await expect.poll(() => retried).toContain(first?.id ?? '-')
  await list.getByRole('link', { name: `Check ${second?.title}` }).click()
  await expect(page.getByRole('checkbox', { name: 'Only values that need a check' })).toBeChecked()
})
