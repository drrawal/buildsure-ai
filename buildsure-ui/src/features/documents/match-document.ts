import type { Doc } from '@/types'

const spaced = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim()
const ending = /[\s_.,()-]*(?:\brev(?:ision)?[\s_.-]*[a-z0-9]{1,3}|[\s_-]r\d{1,2}|[\s_-]v\d{1,2}|\(\d+\)|\d{4}-\d{2}-\d{2}|\d{8}|\bfinal|\bcopy|\blatest)\)?$/i

/** A file name without its ending, revision, version, date and copy number. */
export function baseName(name: string): string {
  let text = name.replace(/\.pdf$/i, '').replaceAll('_', ' ').trim()
  for (let next = text.replace(ending, ''); next && next !== text; next = text.replace(ending, '')) text = next
  return spaced(text)
}

/** The document this file is probably a new revision of. Only a suggestion: a person always decides. */
export function matchDocument(name: string, documents: Doc[]): Doc | undefined {
  const usable = documents.filter((d) => !d.purged)
  const base = baseName(name)
  const same = usable.filter((d) => base && [d.title, d.latest.filename].some((n) => baseName(n) === base))
  if (same.length) return same.length === 1 ? same[0] : undefined
  const numbered = usable.filter((d) => { const number = spaced(d.number); return number.length >= 4 && /\d/.test(number) && ` ${base} `.includes(` ${number} `) })
  return numbered.length === 1 ? numbered[0] : undefined
}
