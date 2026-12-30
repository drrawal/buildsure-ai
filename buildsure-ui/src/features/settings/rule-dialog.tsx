import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Field, Input, Textarea } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { api, unwrap, useAction } from '@/services/api'
import type { Rule } from '@/types'

export const paramLabels: Record<string, string> = {
  under_tolerance_percent: 'Allowed shortfall (%)', over_review_percent: 'Send to review when above requirement by (%)', over_tolerance_percent: 'Allowed excess (%)', compatible: 'Equipment voltages for each system voltage', approved_alternatives: 'Approved alternative refrigerants',
}
type Lists = Record<string, (string | number)[]>
export const listToText = (value: unknown) => Object.entries(value as Lists).map(([k, v]) => `${k}: ${v.join(', ')}`).join('\n')
/** One "key: a, b" pair per line. Throws a readable message when a line has another form. */
export function textToList(text: string, numeric: boolean): Lists {
  return Object.fromEntries(text.split('\n').filter((l) => l.trim()).map((line) => {
    const [key, rest] = line.split(':')
    if (!key?.trim() || rest === undefined) throw new Error(`Write each line as “name: value, value”. Check “${line.trim()}”.`)
    const items = rest.split(',').map((s) => s.trim()).filter(Boolean)
    if (numeric && items.some((i) => !/^\d+$/.test(i))) throw new Error(`Use whole numbers only. Check “${line.trim()}”.`)
    return [key.trim().toUpperCase(), numeric ? items.map(Number) : items.map((i) => i.toUpperCase())]
  }))
}

export function RuleDialog({ rule, onClose }: { rule: Rule; onClose: () => void }) {
  const [form, setForm] = useState(() => Object.fromEntries(Object.entries(rule.params).map(([k, v]) => [k, typeof v === 'object' ? listToText(v) : String(v)])))
  const [reason, setReason] = useState('')
  const [problem, setProblem] = useState('')
  const save = useAction((params: Record<string, unknown>) => unwrap(api.POST('/api/v1/rules/{rule_id}/versions', { params: { path: { rule_id: rule.rule_id } }, body: { params, change_reason: reason } })), { success: `Version ${rule.version + 1} is active and needs approval`, quiet: true, onSuccess: onClose })
  const submit = () => {
    try {
      const params = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, typeof rule.params[k] === 'object' ? textToList(v, k === 'compatible') : v.trim() === '' ? NaN : Number(v)]))
      if (Object.values(params).some((v) => typeof v === 'number' && Number.isNaN(v))) throw new Error('Enter a number for every percentage.')
      setProblem('')
      save.mutate(params)
    } catch (e) { setProblem((e as Error).message) }
  }
  return (
    <Dialog open onClose={onClose} title={`New version of ${rule.title}`} description={`${rule.description} Version ${rule.version} is kept, and past findings still refer to it.`} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" form="rule" busy={save.isPending}>Create version {rule.version + 1}</Button></>}>
      <form id="rule" className="space-y-4" onSubmit={(e) => { e.preventDefault(); submit() }}>
        {Object.entries(form).map(([k, v]) => <Field key={k} label={paramLabels[k] ?? k} error={save.error?.fields[k]} hint={typeof rule.params[k] === 'object' ? (k === 'compatible' ? 'One per line, such as 480: 460' : 'One per line, such as R-410A: R-454B, R-32') : undefined}>{(f) => typeof rule.params[k] === 'object' ? <Textarea {...f} className="font-mono" value={v} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /> : <Input {...f} type="number" min={0} max={100} step="any" className="max-w-32 font-mono" value={v} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />}</Field>)}
        <Field label="Reason for the change" required>{(f) => <Textarea {...f} required minLength={3} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
        {(problem || save.error) && <p role="alert" className="text-sm text-danger-text">{problem || save.error?.message}</p>}
      </form>
    </Dialog>
  )
}
