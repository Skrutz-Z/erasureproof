import { RESIDUE_NAME, STORE_NAME, STORES } from '../labels'
import type { ResidueState, Store } from '../types'

const shortName = (s: Store) => (s === 'conversation' ? 'Chats' : STORE_NAME[s])

export interface ResidueRow { name: string; states: Record<string, ResidueState> }

/**
 * One mark per copy, in the store that holds it. Each row is the same set of copies at a
 * different moment, so a filled mark that empties is a copy that stopped being readable.
 */
export function ResidueMap({ records, rows }: {
  records: { record_id: string; store: Store }[]
  rows: ResidueRow[]
}) {
  const columns = STORES.map((store) => ({
    store,
    ids: records.filter((r) => r.store === store).map((r) => r.record_id),
  })).filter((c) => c.ids.length)

  const cell = (ids: string[], row: ResidueRow) => {
    const open = ids.filter((id) => row.states[id] === 'recoverable').length
    return (
      <>
        <span className="marks" aria-hidden="true">
          {ids.map((id) => (
            <i key={id} className={row.states[id] ?? 'gone'} title={RESIDUE_NAME[row.states[id] ?? 'gone']} />
          ))}
        </span>
        <span className="sr-only">{open} of {ids.length} recoverable</span>
      </>
    )
  }
  const open = (row: ResidueRow) =>
    records.filter((r) => row.states[r.record_id] === 'recoverable').length
  const states = new Set(rows.flatMap((r) => Object.values(r.states)))

  return (
    <div className="residue">
      <table className="residue-wide">
        <thead>
          <tr>
            <th scope="col">Copies by store</th>
            {columns.map((c) => <th key={c.store} scope="col">{shortName(c.store)}</th>)}
            <th scope="col" className="num">Recoverable</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.name}>
              <th scope="row">{row.name}</th>
              {columns.map((c) => <td key={c.store}>{cell(c.ids, row)}</td>)}
              <td className="num total">{open(row)}<small> of {records.length}</small></td>
            </tr>
          ))}
        </tbody>
      </table>
      <table className="residue-tall">
        <thead>
          <tr>
            <th scope="col">Store</th>
            {rows.map((r) => <th key={r.name} scope="col">{r.name}</th>)}
          </tr>
        </thead>
        <tbody>
          {columns.map((c) => (
            <tr key={c.store}>
              <th scope="row">{shortName(c.store)}</th>
              {rows.map((r) => <td key={r.name}>{cell(c.ids, r)}</td>)}
            </tr>
          ))}
          <tr>
            <th scope="row">Recoverable</th>
            {rows.map((r) => <td key={r.name} className="total">{open(r)}<small> of {records.length}</small></td>)}
          </tr>
        </tbody>
      </table>
      <ul className="legend">
        <li><i className="recoverable" />Still recoverable</li>
        <li><i className="gone" />Gone</li>
        {states.has('blocked') && <li><i className="blocked" />In a snapshot, blocked at restore</li>}
        {states.has('held') && <li><i className="held" />Sealed under legal hold</li>}
      </ul>
    </div>
  )
}
