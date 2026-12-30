import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import { TooltipProvider } from '@/components/ui/overlay'
import type { Finding, Value } from '@/types'

export function show(ui: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><TooltipProvider><MemoryRouter>{ui}</MemoryRouter></TooltipProvider></QueryClientProvider>)
}

/** Replaces the network with one fixed answer and records each request. */
export function stubFetch(status: number, body: unknown) {
  const calls: { url: string; method: string; body: unknown }[] = []
  vi.stubGlobal('fetch', async (input: Request) => {
    const text = await input.text()
    calls.push({ url: new URL(input.url).pathname, method: input.method, body: text ? JSON.parse(text) : undefined })
    return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
  })
  return calls
}

export const value = (change: Partial<Value> = {}) => ({
  id: 'v1', property: 'AIRFLOW', property_label: 'Supply airflow', dimension: 'airflow', equipment_tag: 'RTU-1', value: '4800', unit: 'cfm', display: '4,800 cfm', raw_text: '4,800',
  conditions: {}, bbox: [1, 2, 3, 4], verification: 'VERIFIED', verification_detail: '', verification_method: '', method: 'pdfplumber', model_confidence: null, corrected: false, correctable: true, corrections: [],
  source: { document_id: 'd1', document_title: 'Product data', revision_id: 'r1', revision_label: '0', page_number: 2 }, ...change,
}) as unknown as Value

export const finding = (change: Partial<Finding> = {}) => ({ id: 'f1', status: 'FAIL', decisions: [], decision: null, evidence: [], ...change }) as unknown as Finding
