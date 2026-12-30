import { expect, test } from 'vitest'
import { fileSize, formatDate, hasWords, initials, plural, timeAgo, words } from './format'

test('calendar dates never move to another day', () => {
  expect(formatDate('2026-05-01')).toContain('1')
  expect(formatDate('2026-05-01')).toContain('May')
  expect(formatDate(null)).toBe('—')
})
test('relative time', () => {
  const now = Date.parse('2026-05-01T12:00:00Z')
  expect(timeAgo('2026-05-01T11:59:30Z', now)).toBe('just now')
  expect(timeAgo('2026-05-01T09:00:00Z', now)).toBe('3 hours ago')
  expect(timeAgo('2026-04-30T11:00:00Z', now)).toBe('yesterday')
})
test('search words match in any order', () => {
  expect(hasWords('RTU-1 Supply airflow', 'airflow rtu-1')).toBe(true)
  expect(hasWords('RTU-1 Supply airflow', 'rtu-2 airflow')).toBe(false)
  expect(hasWords('anything', '')).toBe(true)
})
test('labels', () => {
  expect(words('PENDING_HUMAN_REVIEW')).toBe('Pending human review')
  expect(plural(1, 'page')).toBe('1 page')
  expect(plural(1200, 'page')).toBe('1,200 pages')
  expect([fileSize(10), fileSize(2048), fileSize(5 * 1024 ** 2)]).toEqual(['10 B', '2 KB', '5.0 MB'])
  expect(initials('Ada  Mary Lovelace')).toBe('AM')
})
