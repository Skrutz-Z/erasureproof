import { describe, expect, it } from 'vitest'
import { layout, relatives } from './graph'
import type { LineageRecord } from './types'

const record = (record_id: string, parent_ids: string[] = [], source_id = 's') =>
  ({ record_id, parent_ids, source_id, store: 'memory' }) as unknown as LineageRecord

const records = [
  record('typed'), record('memory', ['typed']), record('vector', ['memory']),
  record('backup', ['typed', 'memory']), record('document', ['typed']),
  record('stray', [], 'untracked'),
]

describe('layout', () => {
  it('puts each record one column past its furthest parent', () => {
    const { placed } = layout(records)
    const x = (id: string) => placed.get(id)!.x
    expect(x('typed')).toBe(0)
    expect(x('memory')).toBe(x('document'))
    expect(x('backup')).toBe(x('vector'))
    expect(x('vector')).toBeGreaterThan(x('memory'))
  })
  it('never overlaps two records', () => {
    const spots = [...layout(records).placed.values()].map((p) => `${p.x},${p.y}`)
    expect(new Set(spots).size).toBe(records.length)
  })
  it('copes with no records', () => {
    expect(layout([]).placed.size).toBe(0)
  })
})

describe('relatives', () => {
  it('follows links both ways without crossing to siblings', () => {
    expect([...relatives(records, 'memory')].sort()).toEqual(['backup', 'memory', 'typed', 'vector'])
    expect([...relatives(records, 'stray')]).toEqual(['stray'])
  })
})
