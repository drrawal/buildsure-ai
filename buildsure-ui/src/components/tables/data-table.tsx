import { useVirtualizer } from '@tanstack/react-virtual'
import {
  flexRender,
  getCoreRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type RowData,
  type RowSelectionState,
  type SortingState,
} from '@tanstack/react-table'
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown, Search } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Input, Select } from '@/components/ui/field'
import { Empty } from '@/components/ui/page'
import { cn } from '@/utils/cn'
import { hasWords, plural } from '@/utils/format'

declare module '@tanstack/react-table' {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface ColumnMeta<TData extends RowData, TValue> {
    className?: string
  }
}

interface Props<T> {
  data: T[]
  columns: ColumnDef<T>[]
  rowId: (row: T) => string
  label: string
  searchLabel?: string
  filters?: ReactNode
  empty?: ReactNode
  initialSort?: SortingState
  /** Adds row selection and shows these actions for the chosen rows. */
  bulkActions?: (rows: T[], clear: () => void) => ReactNode
  onRowClick?: (row: T) => void
}

// TanStack Table returns functions that React Compiler cannot memoize; that is expected here.
/* eslint-disable react-hooks/incompatible-library */
/** Pages longer than this draw only the rows near the visible area. */
const VIRTUAL_FROM = 100

export function DataTable<T>(props: Props<T>) {
  const { data, columns, rowId, label, searchLabel, filters, empty, initialSort = [], bulkActions, onRowClick } = props
  const [sorting, setSorting] = useState<SortingState>(initialSort)
  const [search, setSearch] = useState('')
  const [rowSelection, setRowSelection] = useState<RowSelectionState>({})
  const table = useReactTable({
    data,
    columns,
    getRowId: rowId,
    state: { sorting, globalFilter: search, rowSelection },
    onSortingChange: setSorting,
    onGlobalFilterChange: setSearch,
    onRowSelectionChange: setRowSelection,
    globalFilterFn: (row, _column, query: string) => hasWords(row.getAllCells().filter((c) => c.column.accessorFn).map((c) => String(c.getValue() ?? '')).join(' '), query),
    getColumnCanGlobalFilter: (column) => column.accessorFn !== undefined,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: 25 } },
    autoResetPageIndex: false,
  })
  const total = table.getFilteredRowModel().rows.length
  const { pageIndex, pageSize } = table.getState().pagination
  const page = Math.min(pageIndex, Math.max(0, Math.ceil(total / pageSize) - 1))
  if (page !== pageIndex) table.setPageIndex(page)
  const chosen = bulkActions ? table.getSelectedRowModel().rows.map((r) => r.original) : []

  const rows = table.getRowModel().rows
  const virtual = rows.length > VIRTUAL_FROM
  const scroller = useRef<HTMLDivElement>(null)
  const virtualizer = useVirtualizer({ count: rows.length, getScrollElement: () => scroller.current, estimateSize: () => 57, overscan: 10, enabled: virtual })
  const windowed = virtual ? virtualizer.getVirtualItems() : null
  const drawn = windowed ? windowed.flatMap((item) => rows[item.index] ?? []) : rows
  const before = windowed?.[0]?.start ?? 0
  const after = windowed ? virtualizer.getTotalSize() - (windowed.at(-1)?.end ?? 0) : 0

  return (
    <div>
      {(searchLabel || filters) && (
        <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3">
          {searchLabel && (
            <div className="relative w-full max-w-xs">
              <Search className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 size-4 text-ink-soft" aria-hidden />
              <Input type="search" aria-label={searchLabel} placeholder={searchLabel} value={search} onChange={(e) => setSearch(e.target.value)} className="pl-9" />
            </div>
          )}
          {filters}
        </div>
      )}
      {chosen.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 border-b bg-primary-soft px-4 py-2 text-sm">
          <span className="font-medium">{plural(chosen.length, 'row')} selected</span>
          {bulkActions?.(chosen, () => setRowSelection({}))}
        </div>
      )}
      {total === 0 ? (
        (search && <Empty title="No matches">Try a different search.</Empty>) || empty || <Empty title="Nothing here yet" />
      ) : (
        <div ref={scroller} className={cn('relative overflow-x-auto', virtual && 'max-h-[70vh] overflow-y-auto')} tabIndex={0} role="region" aria-label={label}>
          <table className="w-full text-sm" aria-rowcount={virtual ? rows.length + 1 : undefined}>
            <thead className={cn(virtual && 'sticky top-0 z-10 bg-surface')}>
              {table.getHeaderGroups().map((group) => (
                <tr key={group.id} className="border-b bg-muted/60 text-left text-xs text-ink-soft">
                  {bulkActions && (
                    <th scope="col" className="w-10 pl-4">
                      <input type="checkbox" className="size-4 accent-primary" aria-label="Select all rows on this page" checked={table.getIsAllPageRowsSelected()} onChange={table.getToggleAllPageRowsSelectedHandler()} />
                    </th>
                  )}
                  {group.headers.map((header) => {
                    const sorted = header.column.getIsSorted()
                    const title = flexRender(header.column.columnDef.header, header.getContext())
                    const Icon = sorted === 'asc' ? ArrowUp : sorted === 'desc' ? ArrowDown : ChevronsUpDown
                    return (
                      <th key={header.id} scope="col" className={cn('px-3 py-2.5 font-medium first:pl-4 last:pr-4', header.column.columnDef.meta?.className)} aria-sort={sorted === 'asc' ? 'ascending' : sorted === 'desc' ? 'descending' : undefined}>
                        {header.column.getCanSort() ? (
                          <button type="button" className="inline-flex items-center gap-1 hover:text-ink" onClick={header.column.getToggleSortingHandler()}>
                            {title}
                            <Icon className="size-3" aria-hidden />
                          </button>
                        ) : (
                          title
                        )}
                      </th>
                    )
                  })}
                </tr>
              ))}
            </thead>
            <tbody>
              {before > 0 && <tr aria-hidden><td style={{ height: before }} /></tr>}
              {drawn.map((row, i) => (
                <tr key={row.id} ref={virtual ? virtualizer.measureElement : undefined} data-index={windowed?.[i]?.index} aria-rowindex={windowed?.[i] ? windowed[i].index + 2 : undefined} className={cn('border-b last:border-0 hover:bg-muted/60', onRowClick && 'cursor-pointer')} onClick={onRowClick && ((e) => {
                  // Dialogs opened from a row send their clicks here too, although they are elsewhere on the page.
                  if (e.currentTarget.contains(e.target as Node) && !(e.target as HTMLElement).closest('a,button,input,select,[role=menuitem]')) onRowClick(row.original)
                })}>
                  {bulkActions && (
                    <td className="pl-4">
                      <input type="checkbox" className="size-4 accent-primary" aria-label="Select row" checked={row.getIsSelected()} onChange={row.getToggleSelectedHandler()} />
                    </td>
                  )}
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className={cn('px-3 py-3.5 align-middle first:pl-4 last:pr-4', cell.column.columnDef.meta?.className)}>
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              ))}
              {after > 0 && <tr aria-hidden><td style={{ height: after }} /></tr>}
            </tbody>
          </table>
        </div>
      )}
      {total > 10 && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-2.5 text-sm text-ink-soft">
          <span>{page * pageSize + 1}–{Math.min(total, (page + 1) * pageSize)} of {total.toLocaleString()}</span>
          <div className="flex items-center gap-2">
            <Select aria-label="Rows per page" className="h-8 w-auto" value={pageSize} onChange={(e) => table.setPageSize(Number(e.target.value))}>
              {[10, 25, 50, 100, 1000].map((n) => <option key={n} value={n}>{n.toLocaleString()} per page</option>)}
            </Select>
            <Button variant="secondary" size="icon-sm" aria-label="Previous page" disabled={!table.getCanPreviousPage()} onClick={() => table.previousPage()}><ChevronLeft /></Button>
            <Button variant="secondary" size="icon-sm" aria-label="Next page" disabled={!table.getCanNextPage()} onClick={() => table.nextPage()}><ChevronRight /></Button>
          </div>
        </div>
      )}
    </div>
  )
}
