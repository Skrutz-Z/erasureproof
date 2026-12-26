import { useEffect, useMemo, useState } from 'react'
import { get } from '../api'
import { useApp } from '../app-state'
import { LineageGraph, recordTone } from '../components/LineageGraph'
import { PageHead, Status, TableScroll, Tabs, type Tone } from '../components/ui'
import { ACTION_NAME, count, FOUND_NAME, STATUS_NAME, STORE_NAME, STORES, time, words } from '../labels'
import type { Lineage, LineageRecord, Store } from '../types'

const TONE: Record<LineageRecord['verification_status'], Tone> = {
  unverified: 'idle', leaking: 'leak', clear: 'ok', exception: 'held',
}
const STATE_NOTE: Record<string, string> = {
  gone: 'Nothing is stored under this ID any more.',
  ghost: 'The row is gone, but its vector is still in the search index.',
  sealed: 'Sealed in the legal hold vault. Not readable here.',
  unreadable: 'Ciphertext only. Its key has been destroyed.',
  tombstoned: 'Empty, and marked so an upstream sync cannot refill it.',
  redacted: 'The content was removed and the log line kept.',
}

/** A snapshot entry holds several records as JSON; everything else is plain text. */
function contents(record: LineageRecord): string[] {
  if (record.content === null) return [STATE_NOTE[record.content_state] ?? 'Not readable.']
  if (record.store !== 'backup') return [record.content]
  const entries = JSON.parse(record.content) as { store: Store; text: string }[]
  return entries.map((e) => `${STORE_NAME[e.store]}: ${e.text}`)
}

function Detail({ record, onClose }: { record: LineageRecord; onClose: () => void }) {
  return (
    <aside className="detail" aria-label="Selected record">
      <div className="detail-head">
        <h2>{words(record.kind)}</h2>
        <button className="quiet" onClick={onClose}>Close</button>
      </div>
      <div className="content">{contents(record).map((t) => <p key={t}>{t}</p>)}</div>
      {record.deletion_status === 'restore_blocked' && <p className="small">These bytes stay on immutable media until the snapshot expires. A restore skips them.</p>}
      <dl className="pairs">
        <dt>Record ID</dt><dd><code>{record.record_id}</code></dd>
        <dt>Source</dt><dd><code>{record.source_id}</code></dd>
        <dt>Made from</dt>
        <dd>{record.parent_ids.length ? record.parent_ids.map((p) => <code key={p}>{p} </code>) : 'No recorded parent'}</dd>
        <dt>How it was made</dt><dd>{words(record.transform)}</dd>
        <dt>Store</dt><dd>{STORE_NAME[record.store]}</dd>
        <dt>Created</dt><dd>{time(record.created_at)}</dd>
        <dt>Retention</dt><dd>{record.retention_class}</dd>
        <dt>Encryption key</dt>
        <dd>{record.key_id ? <><code>{record.key_id}</code> ({record.key_state})</> : 'Not encrypted'}</dd>
        <dt>Found by</dt><dd>{FOUND_NAME[record.found_by]}</dd>
        <dt>Deletion method</dt><dd>{record.action ? ACTION_NAME[record.action] : 'No plan yet'}</dd>
        <dt>Deletion</dt><dd>{STATUS_NAME[record.deletion_status]}</dd>
        <dt>Verification</dt>
        <dd><Status tone={TONE[record.verification_status]}>{STATUS_NAME[record.verification_status]}</Status></dd>
        {record.hold && <><dt>Legal hold</dt><dd>{record.hold.matter}. {record.hold.reason}. Review {record.hold.review_on}.</dd></>}
      </dl>
    </aside>
  )
}

export function LineagePage() {
  const { users, facts, request } = useApp()
  const [userId, setUserId] = useState(request?.user_id ?? 'maya')
  const [chosen, setChosen] = useState<string | null>(request?.fact_ids[0] ?? null)
  const [data, setData] = useState<Lineage | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [store, setStore] = useState('all')
  const [status, setStatus] = useState('all')
  const [risk, setRisk] = useState('all')

  const mine = facts.filter((f) => f.user_id === userId)
  const factId = mine.find((f) => f.fact_id === chosen)?.fact_id ?? mine[0]?.fact_id
  const stamp = `${request?.request_id}:${request?.stage}:${request?.runs.length}`

  useEffect(() => {
    if (!factId) return
    let live = true
    get<Lineage>(`/api/lineage/${userId}/${factId}`).then(
      (d) => { if (live) { setData(d); setFailed(null) } },
      (e: unknown) => { if (live) setFailed(e instanceof Error ? e.message : String(e)) },
    )
    return () => { live = false }
  }, [userId, factId, stamp])

  const shown = useMemo(
    () => (data?.records ?? []).filter((r) =>
      (store === 'all' || r.store === store) &&
      (status === 'all' || r.deletion_status === status || r.verification_status === status) &&
      (risk === 'all' || r.risk === risk)),
    [data, store, status, risk],
  )
  const visible = useMemo(() => new Set(shown.map((r) => r.record_id)), [shown])
  const record = data?.records.find((r) => r.record_id === selected)
  const statuses = [...new Set((data?.records ?? []).flatMap((r) => [r.deletion_status, r.verification_status]))]
  const filtered = store !== 'all' || status !== 'all' || risk !== 'all'

  return (
    <>
      <PageHead title="Follow one sentence through the system">
        Pick a person and something they said. Everything drawn here was made from that one sentence.
      </PageHead>

      <div className="controls">
        <Tabs
          label="Person" value={userId}
          options={users.map((u) => ({ id: u.user_id, name: u.name }))}
          onChange={(id) => { setUserId(id); setSelected(null) }}
        />
        <label>Fact
          <select value={factId ?? ''} onChange={(e) => { setChosen(e.target.value); setSelected(null) }}>
            {mine.map((f) => <option key={f.fact_id} value={f.fact_id}>{f.title}</option>)}
          </select>
        </label>
      </div>

      {failed && <p role="alert">{failed}</p>}
      {data && (
        <>
          <blockquote>{data.fact.statement}</blockquote>
          <div className="controls filters">
            <label>Store
              <select value={store} onChange={(e) => setStore(e.target.value)}>
                <option value="all">All stores</option>
                {STORES.map((s) => <option key={s} value={s}>{STORE_NAME[s]}</option>)}
              </select>
            </label>
            <label>Status
              <select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="all">Any status</option>
                {statuses.map((s) => <option key={s} value={s}>{STATUS_NAME[s]}</option>)}
              </select>
            </label>
            <label>Risk
              <select value={risk} onChange={(e) => setRisk(e.target.value)}>
                <option value="all">Any risk</option>
                <option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
              </select>
            </label>
            {filtered && <button className="quiet" onClick={() => { setStore('all'); setStatus('all'); setRisk('all') }}>Clear filters</button>}
          </div>

          <p aria-live="polite">
            {count(data.records.length, 'record')} across {count(new Set(data.records.map((r) => r.store)).size, 'store')}.{' '}
            {data.records.filter((r) => recordTone(r) === 'leak').length > 0 &&
              `${data.records.filter((r) => recordTone(r) === 'leak').length} still give it away.`}
          </p>
          <div className={record ? 'graph-area with-detail' : 'graph-area'}>
            <div className="panel graph-panel">
              <LineageGraph records={data.records} selected={selected} visible={visible} onSelect={setSelected} />
              <ul className="legend">
                <li><i className="idle" />Not verified yet</li>
                <li><i className="recoverable" />Still recoverable</li>
                <li><i className="gone" />Not recoverable</li>
                <li><i className="held" />On legal hold</li>
              </ul>
            </div>
            {record && <Detail record={record} onClose={() => setSelected(null)} />}
          </div>

          <h2>Records</h2>
          {shown.length === 0 ? <p>No records match these filters.</p> : (
            <TableScroll label="Records for this fact">
              <table>
                <thead><tr>
                  <th scope="col">Record</th><th scope="col">Made by</th><th scope="col">Store</th><th scope="col">Risk</th>
                  <th scope="col">Deletion method</th><th scope="col">Deletion</th><th scope="col">Verification</th>
                </tr></thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.record_id} className={r.record_id === selected ? 'chosen' : ''}>
                      <th scope="row"><button className="link" onClick={() => setSelected(r.record_id)}>{words(r.kind)}</button></th>
                      <td>{words(r.transform)}</td>
                      <td>{STORE_NAME[r.store]}</td>
                      <td>{words(r.risk)}</td>
                      <td>{r.action ? ACTION_NAME[r.action] : 'No plan yet'}</td>
                      <td>{STATUS_NAME[r.deletion_status]}</td>
                      <td><Status tone={TONE[r.verification_status]}>{STATUS_NAME[r.verification_status]}</Status></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          )}
        </>
      )}
    </>
  )
}
