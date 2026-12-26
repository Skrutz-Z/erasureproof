import { describe, expect, it } from 'vitest'
import { count, ms, pct, words } from './labels'

describe('pct', () => {
  it('shows 0% and 100% only when they are exact', () => {
    expect(pct(0)).toBe('0%')
    expect(pct(1)).toBe('100%')
    expect(pct(0.9999)).toBe('99.9%')
    expect(pct(0.0001)).toBe('0.1%')
    expect(pct(0.115)).toBe('11.5%')
  })
})

it('formats counts, times and names', () => {
  expect(count(1, 'copy', 'copies')).toBe('1 copy')
  expect(count(2, 'copy', 'copies')).toBe('2 copies')
  expect(ms(1500)).toBe('1.5 s')
  expect(words('crypto_shred')).toBe('Crypto shred')
})
