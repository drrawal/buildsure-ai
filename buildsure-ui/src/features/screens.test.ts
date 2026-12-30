import { expect, test } from 'vitest'
import { finding } from '@/test/render'
import type { Doc, PageChange, QueueItem, Submittal } from '@/types'
import { approveBy, change, dayLabel } from '@/utils/format'
import { impactText } from './rfis/stages'
import { matchesOnly, stageOf } from './submittals/stages'
import { guessCategory } from './documents/upload-dialog'
import { nextUndecided, progress, toItems } from './compliance/review-items'
import { pace, shares } from './dashboard/dashboard-page'
import { groupMatches, matchesFilters } from './review-queue/queue-page'
import { defaultDocuments, missingFor } from './submittals/start-review-page'
import { changeText, checkProgress, nextUnchecked, tally } from './revisions/changes'
import { showsMark } from './documents/markup-panel'
import { baseName, matchDocument } from './documents/match-document'
import { listToText, textToList } from './settings/rule-dialog'

test('upload category guesses', () => {
  expect(guessCategory('M-601 RTU Schedule.pdf')).toBe('SCHEDULE')
  expect(guessCategory('23 74 13 Packaged Units.pdf')).toBe('SPECIFICATION')
  expect(guessCategory('Mechanical drawings.pdf')).toBe('DRAWING')
  expect(guessCategory('RFI 028 - Condensate Design.pdf')).toBe('OTHER')
  expect(guessCategory('Level_2_FCU_Contract_Document_Clouded_Markups.pdf')).toBe('DRAWING')
  expect(guessCategory('Invoice-0002.pdf')).toBe('OTHER')
  expect(guessCategory('Model 48TC.pdf')).toBe('PRODUCT_DATA')
})
test('queue filters combine', () => {
  const item = { finding: { issue: 'FAILED', decision: null }, reviewer: { id: 'me' }, overdue: true, priority: 'HIGH' } as unknown as QueueItem
  expect(matchesFilters(item, {}, 'me')).toBe(true)
  expect(matchesFilters(item, { issue: 'FAILED', reviewer: 'me', when: 'overdue', priority: 'HIGH', decision: 'open' }, 'me')).toBe(true)
  expect(matchesFilters(item, { reviewer: 'me' }, 'other')).toBe(false)
  expect(matchesFilters(item, { issue: 'MISSING' }, 'me')).toBe(false)
  expect(matchesFilters(item, { decision: 'DEFER' }, 'me')).toBe(false)
})
test('rule lists survive editing and reject bad lines', () => {
  const list = { '208': [208, 200], '480': [460] }
  expect(textToList(listToText(list), true)).toEqual(list)
  expect(textToList('r-410a: r-454b, R-32', false)).toEqual({ 'R-410A': ['R-454B', 'R-32'] })
  expect(() => textToList('480 460', true)).toThrow(/name: value/)
  expect(() => textToList('480: 4x0', true)).toThrow(/whole numbers/)
})

const decided = (action: string) => ({ decision: { action } as never })
const list = [
  finding({ id: 'a', status: 'FAIL', issue: 'FAILED', equipment_tag: 'RTU-1' }),
  finding({ id: 'b', status: 'FAIL', issue: 'FAILED', equipment_tag: 'RTU-1', ...decided('DEFER') }),
  finding({ id: 'c', status: 'NEEDS_REVIEW', issue: 'MATCH', equipment_tag: 'RTU-2' }),
  finding({ id: 'd', status: 'NEEDS_REVIEW', issue: 'MATCH', equipment_tag: 'RTU-2' }),
  finding({ id: 'e', status: 'NEEDS_REVIEW', issue: 'MISSING', equipment_tag: 'RTU-1', ...decided('ACCEPT') }),
  finding({ id: 'f', status: 'PASS', issue: '', equipment_tag: 'RTU-1' }),
]
test('a unit without a confirmed match is one item until it is expanded', () => {
  expect(toItems(list, new Set()).map((i) => [i.finding.id, i.match?.length])).toEqual([['a', undefined], ['b', undefined], ['c', 2], ['e', undefined], ['f', undefined]])
  expect(toItems(list, new Set(['RTU-2']))).toHaveLength(6)
})
test('progress counts only accepted and rejected findings', () => {
  expect(progress(list)).toEqual({ total: 5, done: 1 })
})
test('the next finding skips decided ones, goes round once and never returns the same one', () => {
  const items = toItems(list, new Set())
  expect(nextUndecided(items, undefined)?.finding.id).toBe('a')
  expect(nextUndecided(items, 'a')?.finding.id).toBe('c')
  expect(nextUndecided(items, 'c')?.finding.id).toBe('a')
  expect(nextUndecided(items.slice(0, 1), 'a')).toBeUndefined()
})
test('the queue shows one row for each unconfirmed unit', () => {
  const queue = list.slice(0, 4).map((f) => ({ finding: f, submittal_id: 's' })) as unknown as QueueItem[]
  expect(groupMatches(queue).map((q) => [q.finding.id, q.waiting])).toEqual([['a', undefined], ['b', undefined], ['c', 2]])
})
test('what is missing before a review can start', () => {
  expect(missingFor([])).toEqual({ schedule: true, product: true, specification: true })
  expect(missingFor(['DRAWING', 'PRODUCT_DATA'])).toEqual({ schedule: false, product: false, specification: true })
  const doc = (id: string, category: string, status = 'READY') => ({ id, category, purged: false, latest: { status } }) as unknown as Doc
  // Without a schedule, the project's only drawing set supplies the requirements.
  expect(defaultDocuments([doc('1', 'DRAWING'), doc('2', 'PRODUCT_DATA')])).toEqual(['1'])
  expect(defaultDocuments([doc('1', 'DRAWING'), doc('2', 'DRAWING')])).toEqual([])
  expect(defaultDocuments([doc('1', 'SCHEDULE'), doc('2', 'SPECIFICATION'), doc('3', 'SPECIFICATION'), doc('4', 'PRODUCT_DATA')])).toEqual(['1'])
})
test('compliance shares add up to 100 and leave out checks that do not apply', () => {
  expect(shares({ PASS: 74, FAIL: 3, NEEDS_REVIEW: 11, NOT_APPLICABLE: 26 })).toEqual({ compliant: 84, issues: 3, pending: 13, pass: 74, total: 88 })
  expect(shares({}).total).toBe(0)
})
test('the review pace compares two months, and needs an earlier month to do so', () => {
  const weeks = (...n: number[]) => n.map((decisions) => ({ decisions }))
  expect(pace(weeks(0, 0, 0, 0, 0, 0, 3, 0))).toBe('3 findings decided this month.')
  expect(pace(weeks(5, 5, 0, 0, 5, 5, 5, 0))).toBe('Review decisions are 50% up this month.')
  expect(pace(weeks(5, 5, 0, 0, 5, 0, 0, 0))).toBe('Review decisions are 50% down this month.')
})
test('changes in a total', () => {
  expect([change(0, 3), change(50, 56), change(4, 3), change(2, 2)]).toEqual(['+3', '+12%', '-25%', 'No change'])
})

test('drawing changes: wording, progress and what comes next', () => {
  const change = (key: string, over: Partial<PageChange>): PageChange => ({ key, group: 'TEXT', kind: 'CHANGED', label: '', old_text: '36', new_text: '48', old_box: null, new_box: null, check: null, ...over })
  const check = { verdict: 'FOLLOW_UP', note: 'x', user: { id: 'u', name: 'U', title: '' }, created_at: '' } as const
  const all = [change('a', {}), change('b', { check }), change('c', { group: 'DRAWING', kind: 'ADDED' }), change('m', { group: 'MOVED', kind: 'MOVED' })]
  expect(all.map(changeText)).toEqual(['36 → 48', '36 → 48', 'New lines or symbols', '48'])
  expect(checkProgress(all)).toEqual({ done: 1, total: 3, followUp: 1, rejected: 0 })
  expect(tally(all)).toEqual({ OK: 0, REJECTED: 0, FOLLOW_UP: 1 })
  expect(nextUnchecked(all, 'a')).toBe('c')
  expect(nextUnchecked(all, 'c')).toBe('a')
  expect(nextUnchecked([all[1]!], 'b')).toBeNull()
})
test('mark filters', () => {
  const open = { severity: 'ADVISORY', resolved_at: null } as const
  expect([showsMark(open, 'ALL'), showsMark(open, 'OPEN'), showsMark(open, 'MUST_RESOLVE'), showsMark({ ...open, resolved_at: 'now' }, 'ADVISORY')]).toEqual([true, true, false, false])
})
test('dates say how far away they are, without shifting between time zones', () => {
  const now = new Date(2026, 11, 29, 23, 30)
  expect(['2026-12-29', '2026-12-30', '2027-01-02', '2026-12-28', '2026-12-20'].map((d) => dayLabel(d, now))).toEqual(['Today', 'Tomorrow', 'In 4 days', '1 day late', '9 days late'])
  expect(approveBy('2027-03-01', '8')).toBe('2027-01-04')
  expect(approveBy('2027-03-01', '')).toBe('2027-03-01')
  expect(approveBy('', '8')).toBeNull()
})
test('a replaced submittal belongs to no step', () => {
  const s = { status: 'REJECTED', superseded_by_id: null, overdue: true, waiting_on: { id: 'me' }, delivery_at_risk: false } as unknown as Submittal
  expect([stageOf(s), stageOf({ ...s, superseded_by_id: 'x' })]).toEqual(['back', 'replaced'])
  expect(['mine', 'late', 'delivery', 'replaced', ''].map((only) => matchesOnly(s, only, 'me'))).toEqual([true, true, false, false, true])
  expect(matchesOnly({ ...s, waiting_on: null }, 'mine', undefined)).toBe(false)
})
test('the impact of a question in a few words', () => {
  expect(impactText({ cost_impact: 'YES', schedule_impact: 'YES', schedule_days: 5 })).toBe('Cost, 5 days delay')
  expect(impactText({ cost_impact: 'NONE', schedule_impact: 'UNKNOWN', schedule_days: null })).toBe('')
})
test('a file name is recognised as a new revision of a document', () => {
  expect(['M-601 Schedule.pdf', 'M-601_Schedule_Rev2.pdf', 'm-601 schedule rev. B (1).pdf', 'M-601 Schedule - v3 2026-12-01.PDF', 'M-601 Schedule R1.pdf'].map(baseName)).toEqual(Array(5).fill('m 601 schedule'))
  const doc = (id: string, title: string, number: string, change = {}) => ({ id, title, number, purged: false, latest: { filename: `${title}.pdf` }, ...change }) as unknown as Doc
  const all = [doc('a', 'M-601 Schedule', 'M-601'), doc('b', 'Northwind RTU-1 data', 'NW-RTU-1'), doc('c', 'Northwind RTU-10 data', 'NW-RTU-10'), doc('d', 'Old plan', 'M-900', { purged: true }), doc('e', 'Notes', '')]
  expect(matchDocument('M-601 Schedule rev 2.pdf', all)?.id).toBe('a')
  expect(matchDocument('Addendum 3 to M-601.pdf', all)?.id).toBe('a')
  expect(matchDocument('NW-RTU-10 submittal.pdf', all)?.id).toBe('c')
  expect(['M-6011.pdf', 'M-900.pdf', 'Catalog.pdf', 'rev 2.pdf'].map((n) => matchDocument(n, all))).toEqual([undefined, undefined, undefined, undefined])
  // Two candidates are no answer.
  expect(matchDocument('Notes.pdf', [...all, doc('f', 'Notes', '')])).toBeUndefined()
})
