/** Amounts arrive as exact decimal text. They are only formatted here, never calculated. */
export function money(value: string): string {
  const [whole = '0', cents = ''] = value.split('.')
  return `${whole.replace(/\B(?=(\d{3})+$)/g, ',')}.${cents.padEnd(2, '0').slice(0, 2)}`
}

/** The same limits as the server: up to 4 decimals, not negative. */
export const isAmount = (value: string) => value.trim() === '' || /^\d{1,9}(\.\d{1,4})?$/.test(value.trim().replaceAll(',', ''))
