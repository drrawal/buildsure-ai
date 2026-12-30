import { expect, get, projectId, signIn, test, type Doc } from './helpers'

const plan = async (page: Parameters<typeof projectId>[0]) => (await get<Doc[]>(page, `/documents?project_id=${await projectId(page, 'P-1042')}`)).find((d) => d.number === 'M-201')

test('compare two revisions of a drawing and check the changes', async ({ page }) => {
  await signIn(page, 'engineer')
  await page.goto(`/revisions?document=${(await plan(page))?.id}`)
  const list = page.getByRole('region', { name: 'Changes list' })
  await expect(list.getByText('26x18 → 30x18')).toBeVisible()
  await expect(list.getByText('New lines or symbols').first()).toBeVisible()
  const [before, after] = [page.getByRole('region', { name: 'Revision 0', exact: true }), page.getByRole('region', { name: 'Revision 1', exact: true })]
  // The same change is marked on both sheets, and selecting it zooms both to it.
  await list.getByRole('button', { name: /26x18/ }).click()
  await expect(before.locator('rect[data-active]')).toHaveCount(1)
  await expect(after.locator('rect[data-active]')).toBeInViewport()
  await expect(page.getByText('100%')).toHaveCount(0)

  const number = /#(\d+)/.exec((await list.getByRole('button', { name: /26x18/ }).textContent()) ?? '')?.[1]
  await page.getByRole('button', { name: `Mark change ${number} as checked` }).click()
  await expect(list.getByText(/Checked by Priya Raman/)).toBeVisible()
  await expect(page.getByRole('progressbar', { name: /Checked/ })).toHaveAttribute('aria-valuenow', '1')

  await page.getByRole('button', { name: /^Follow up change/ }).first().click()
  await page.getByLabel(/What needs a follow-up/).fill('Who asked for this?')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(list.getByText('Who asked for this?')).toBeVisible()
  await page.getByRole('button', { name: 'Write an RFI' }).click()
  await expect(page.getByLabel(/^Question/)).toHaveValue(/Who asked for this\?/)
  await page.getByRole('button', { name: 'Cancel' }).click()

  await page.getByRole('button', { name: 'One on top of the other' }).click()
  await expect(page.getByRole('region', { name: 'Revisions 0 and 1', exact: true }).locator('img')).toBeVisible()
  await expect(before).toHaveCount(0)
})

test('mark up a drawing, reply and resolve', async ({ page }) => {
  await signIn(page, 'reviewer')
  await page.goto(`/documents/${(await plan(page))?.id}`)
  const tools = page.getByRole('toolbar', { name: 'Markup tools' })
  await tools.getByRole('button', { name: 'Box' }).click()
  const sheet = page.getByRole('group', { name: /Drag to draw/ })
  const area = await sheet.boundingBox()
  if (!area) throw new Error('No page')
  await page.mouse.move(area.x + 60, area.y + 60)
  await page.mouse.down()
  await page.mouse.move(area.x + 200, area.y + 150, { steps: 4 })
  await page.mouse.up()
  await page.getByLabel(/^Note/).fill('This opening is missing on the structural plan.')
  await page.getByRole('button', { name: 'Save' }).click()
  const mark = page.getByRole('button', { name: /^Mark A\d+: This opening/ })
  await expect(mark).toBeVisible()
  const drawn = await mark.boundingBox()
  expect(Math.abs((drawn?.x ?? 0) - area.x - 60)).toBeLessThan(12)

  await page.getByLabel('Add a comment').fill('Structure confirms.')
  await page.getByRole('button', { name: 'Comment', exact: true }).click()
  await expect(page.getByText('Structure confirms.')).toBeVisible()
  await page.getByRole('button', { name: 'Resolve', exact: true }).click()
  await expect(page.getByText(/Resolved by Sam Okafor/)).toBeVisible()
  await page.getByRole('button', { name: 'Filter annotations' }).click()
  await page.getByRole('menuitem', { name: 'Open', exact: true }).click()
  await expect(mark).toHaveCount(0)

  // The panel can float over the drawing. A mark under it is then moved into view.
  const panel = page.getByRole('complementary', { name: 'Document details' })
  const region = page.getByRole('region', { name: 'Page 1' })
  const docked = (await region.boundingBox())?.width ?? 0
  await page.getByRole('button', { name: 'Pin the panel' }).click()
  expect((await region.boundingBox())?.width).toBeGreaterThan(docked + 200)
  await page.getByRole('button', { name: 'Fit width' }).click()
  await page.getByRole('button', { name: 'Zoom in' }).click()
  await panel.getByRole('button', { name: /Show the size and fire rating/ }).click()
  const [shape, side] = [await page.getByRole('button', { name: /^Mark A1:/ }).boundingBox(), await panel.boundingBox()]
  expect((shape?.x ?? 0) + (shape?.width ?? 0)).toBeLessThanOrEqual(side?.x ?? 0)
  await tools.getByRole('button', { name: 'Cloud' }).click()
  await expect(panel).toBeHidden()
  await tools.getByRole('button', { name: 'Select' }).click()
  await page.getByRole('button', { name: 'Close the side panel' }).click()
  await expect(panel).toBeHidden()
  await page.getByRole('tab', { name: 'Properties' }).click()
  await expect(panel.getByText('Extraction method')).toBeVisible()
  await page.getByRole('tab', { name: /^Annotations/ }).click()

  // Ctrl and the wheel zoom the drawing, and Whole page brings all of it back.
  const width = async () => (await page.getByRole('img', { name: 'Image of page 1' }).boundingBox())?.width ?? 0
  await page.getByRole('button', { name: 'Whole page' }).click()
  const whole = await width()
  await region.hover()
  await page.keyboard.down('Control')
  await page.mouse.wheel(0, -300)
  await page.keyboard.up('Control')
  await expect.poll(width).toBeGreaterThan(whole * 1.1)
  await page.getByRole('button', { name: 'Whole page' }).click()
  await expect.poll(width).toBe(whole)

  // Someone without permission sees the marks but gets no drawing tools.
  await signIn(page, 'viewer')
  await page.reload()
  await expect(page.getByRole('button', { name: /^Mark A1:/ })).toBeVisible()
  await expect(tools.getByRole('button', { name: 'Box' })).toHaveCount(0)
  await expect(page.getByText('View only')).toBeVisible()
})
