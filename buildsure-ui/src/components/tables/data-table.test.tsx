import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { show } from '@/test/render'
import { DataTable } from './data-table'

const rows = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `r${i}`, name: `Unit ${String(i).padStart(3, '0')}`, size: (i * 7) % 11 }))
const columns = [{ accessorKey: 'name', header: 'Name' }, { accessorKey: 'size', header: 'Size' }]
const body = () => within(screen.getAllByRole('rowgroup')[1]!).getAllByRole('row').map((r) => r.textContent)

test('sorts, searches and pages', async () => {
  const user = userEvent.setup()
  show(<DataTable label="Units" data={rows(30)} columns={columns} rowId={(r) => r.id} searchLabel="Search units" />)
  expect(body()).toHaveLength(25)
  await user.click(screen.getByRole('button', { name: 'Next page' }))
  expect(body()).toHaveLength(5)
  await user.type(screen.getByRole('searchbox', { name: 'Search units' }), 'Unit 00')
  expect(body()).toHaveLength(10)
  await user.click(screen.getByRole('button', { name: 'Name' }))
  await user.click(screen.getByRole('button', { name: 'Name' }))
  expect(screen.getByRole('columnheader', { name: 'Name' })).toHaveAttribute('aria-sort', 'descending')
  expect(body()[0]).toContain('Unit 009')
  await user.type(screen.getByRole('searchbox'), 'zzz')
  expect(screen.getByText('No matches')).toBeVisible()
})
test('bulk actions receive the chosen rows, and ticking does not open the row', async () => {
  const user = userEvent.setup()
  const open = vi.fn()
  const act = vi.fn()
  show(<DataTable label="Units" data={rows(3)} columns={columns} rowId={(r) => r.id} onRowClick={open} bulkActions={(chosen, clear) => <button onClick={() => { act(chosen.map((r) => r.id)); clear() }}>Go</button>} />)
  await user.click(screen.getAllByRole('checkbox', { name: 'Select row' })[1]!)
  expect(open).not.toHaveBeenCalled()
  await user.click(screen.getByRole('button', { name: 'Go' }))
  expect(act).toHaveBeenCalledWith(['r1'])
  expect(screen.queryByRole('button', { name: 'Go' })).toBeNull()
  await user.click(screen.getByText('Unit 002'))
  expect(open).toHaveBeenCalledWith(expect.objectContaining({ id: 'r2' }))
})
test('long pages draw only part of the rows', async () => {
  // jsdom has no layout, so give the scroll area a size.
  vi.spyOn(Element.prototype, 'clientHeight', 'get').mockReturnValue(600)
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(57)
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(800)
  show(<DataTable label="Units" data={rows(900)} columns={columns} rowId={(r) => r.id} />)
  await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Rows per page' }), '1000')
  expect(screen.getByRole('table')).toHaveAttribute('aria-rowcount', '901')
  expect(body().length).toBeGreaterThan(5)
  expect(body().length).toBeLessThan(100)
})
