import { expect, test } from 'vitest'
import { isAmount, money } from './money'

test('shows exact amounts with separators and two decimals', () => {
  expect(money('1234567.5')).toBe('1,234,567.50')
  expect(money('0')).toBe('0.00')
  // One more digit than a JavaScript number can hold exactly.
  expect(money('90071992547409931.05')).toBe('90,071,992,547,409,931.05')
})

test('accepts what the server accepts', () => {
  for (const good of ['', '0', '1,250.5', '12.3456']) expect(isAmount(good), good).toBe(true)
  for (const bad of ['-1', '1e3', 'abc', '1.23456', '12345678901']) expect(isAmount(bad), bad).toBe(false)
})
