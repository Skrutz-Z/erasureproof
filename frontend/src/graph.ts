import type { LineageRecord } from './types'

export const NODE = { width: 154, height: 46, gapX: 34, gapY: 8 }

export interface Placed { record: LineageRecord; x: number; y: number }

/** Places records in columns by how many steps they are from what the person typed. */
export function layout(records: LineageRecord[]) {
  const byId = new Map(records.map((r) => [r.record_id, r]))
  const depths = new Map<string, number>()
  const depth = (r: LineageRecord): number => {
    const known = depths.get(r.record_id)
    if (known !== undefined) return known
    const parents = r.parent_ids.flatMap((p) => byId.get(p) ?? [])
    const value = parents.length ? Math.max(...parents.map(depth)) + 1 : 0
    depths.set(r.record_id, value)
    return value
  }
  const tracked = records.filter((r) => r.source_id !== 'untracked')
  const columns: LineageRecord[][] = []
  for (const r of tracked) (columns[depth(r)] ??= []).push(r)
  // Memory feeds the most children, so it goes first in its column to keep lines short.
  columns[1]?.sort((a, b) => Number(b.store === 'memory') - Number(a.store === 'memory'))
  // Keep children level with their parents, so fewer lines cross.
  for (let c = 2; c < columns.length; c++) {
    const above = columns[c - 1]?.map((r) => r.record_id) ?? []
    const rank = (r: LineageRecord) => Math.max(...r.parent_ids.map((p) => above.indexOf(p)))
    columns[c]?.sort((a, b) => rank(a) - rank(b))
  }
  const untracked = records.filter((r) => r.source_id === 'untracked')

  const rows = Math.max(1, ...columns.map((c) => c.length))
  const tall = rows * (NODE.height + NODE.gapY) - NODE.gapY
  const placed = new Map<string, Placed>()
  columns.forEach((column, c) => {
    column.forEach((record, i) =>
      placed.set(record.record_id, {
        record,
        x: c * (NODE.width + NODE.gapX),
        y: i * (NODE.height + NODE.gapY),
      }),
    )
  })
  // Copies with no recorded parent sit alone at the lower left, joined to nothing.
  untracked.forEach((record, i) =>
    placed.set(record.record_id, {
      record,
      x: 0,
      y: tall - (untracked.length - i) * (NODE.height + NODE.gapY) + NODE.gapY,
    }),
  )
  return {
    placed,
    width: columns.length * (NODE.width + NODE.gapX) - NODE.gapX,
    height: tall,
  }
}

/** Every record upstream and downstream of one record, itself included. */
export function relatives(records: LineageRecord[], id: string): Set<string> {
  const byId = new Map(records.map((r) => [r.record_id, r]))
  const children = new Map<string, string[]>()
  for (const r of records)
    for (const p of r.parent_ids) children.set(p, [...(children.get(p) ?? []), r.record_id])
  const walk = (start: string, next: (id: string) => string[]) => {
    const seen = new Set([start])
    const queue = [start]
    for (let at = queue.pop(); at !== undefined; at = queue.pop())
      for (const n of next(at))
        if (!seen.has(n) && byId.has(n)) {
          seen.add(n)
          queue.push(n)
        }
    return seen
  }
  return new Set([
    ...walk(id, (x) => byId.get(x)?.parent_ids ?? []),
    ...walk(id, (x) => children.get(x) ?? []),
  ])
}
