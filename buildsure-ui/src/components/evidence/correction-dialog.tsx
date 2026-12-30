import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Field, Input, Select, Textarea } from '@/components/ui/field'
import { Dialog } from '@/components/ui/overlay'
import { api, unwrap, useAction } from '@/services/api'
import type { Value } from '@/types'

const units: Record<string, string[]> = {
  airflow: ['cfm', 'L/s', 'm3/h'], pressure: ['in.wg', 'Pa'], capacity: ['MBH', 'Btu/h', 'ton', 'kW'], mass: ['lb', 'kg'],
  length: ['in', 'ft', 'mm'], voltage: ['V'], current: ['A'], frequency: ['Hz'], temperature: ['F'],
}

/** Corrects a value, or confirms it unchanged. The original reading is always kept. */
export function CorrectionDialog({ value, onClose, onSaved }: { value: Value; onClose: () => void; onSaved?: () => void }) {
  const choices = units[value.dimension] ?? []
  const [text, setText] = useState(value.value)
  const [unit, setUnit] = useState(value.unit || (choices[0] ?? ''))
  const [conditions, setConditions] = useState(value.conditions)
  const [reason, setReason] = useState('')
  const unchanged = text === value.value && unit === value.unit && JSON.stringify(conditions) === JSON.stringify(value.conditions)
  const save = useAction(
    () => unwrap(api.POST('/api/v1/evidence/{value_id}/corrections', { params: { path: { value_id: value.id } }, body: { value: text, unit, conditions, reason } })),
    { success: unchanged ? 'Value confirmed. Affected checks ran again.' : 'Value corrected. Affected checks ran again.', quiet: true, onSuccess: () => { onSaved?.(); onClose() } },
  )
  const set = (key: string, next: string) => setConditions({ ...conditions, [key]: next })
  return (
    <Dialog
      open
      onClose={onClose}
      title={`${value.equipment_tag ? `${value.equipment_tag}: ` : ''}${value.property_label}`}
      description={`Read from the source as “${value.raw_text}”. The original reading stays in the history.`}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="correction" busy={save.isPending}>{unchanged ? 'Confirm value' : 'Save correction'}</Button>
        </>
      }
    >
      <form id="correction" className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined) }}>
        <div className="grid grid-cols-[1fr_8rem] gap-3">
          <Field label="Value" required error={save.error?.fields.value}>{(f) => <Input {...f} autoFocus required className="font-mono" value={text} onChange={(e) => setText(e.target.value)} />}</Field>
          {choices.length > 0 && (
            <Field label="Unit" error={save.error?.fields.unit}>{(f) => <Select {...f} value={unit} onChange={(e) => setUnit(e.target.value)}>{choices.map((u) => <option key={u}>{u}</option>)}</Select>}</Field>
          )}
        </div>
        {value.property === 'AIRFLOW' && (
          <div className="grid grid-cols-[1fr_8rem] gap-3">
            <Field label="Rated at external static pressure" hint="Leave empty to use the unit’s separate static pressure value.">
              {(f) => <Input {...f} className="font-mono" value={conditions.esp ?? ''} onChange={(e) => {
                const rest = Object.fromEntries(Object.entries(conditions).filter(([k]) => k !== 'esp' && k !== 'esp_unit'))
                setConditions(e.target.value ? { ...rest, esp: e.target.value, esp_unit: conditions.esp_unit ?? 'in.wg' } : rest)
              }} />}
            </Field>
            {conditions.esp && <Field label="Unit">{(f) => <Select {...f} value={conditions.esp_unit} onChange={(e) => set('esp_unit', e.target.value)}>{(units.pressure ?? []).map((u) => <option key={u}>{u}</option>)}</Select>}</Field>}
          </div>
        )}
        {value.property === 'HEATING_CAPACITY' && (
          <Field label="Capacity basis">{(f) => (
            <Select {...f} value={conditions.basis} onChange={(e) => set('basis', e.target.value)}>
              <option value="UNSTATED">Not stated</option><option value="OUTPUT">Output</option><option value="INPUT">Input</option>
            </Select>
          )}</Field>
        )}
        {value.property === 'EFFICIENCY' && (
          <Field label="Metric">{(f) => <Select {...f} value={conditions.metric} onChange={(e) => set('metric', e.target.value)}>{['IEER', 'EER', 'EER2', 'SEER', 'SEER2'].map((m) => <option key={m}>{m}</option>)}</Select>}</Field>
        )}
        <Field label={unchanged ? 'How did you confirm it?' : 'Reason'} required>{(f) => <Textarea {...f} required minLength={3} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
        {save.error && <p role="alert" className="text-sm text-danger-text">{save.error.message}</p>}
      </form>
    </Dialog>
  )
}
