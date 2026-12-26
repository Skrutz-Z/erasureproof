import { ACTION_NAME, STATUS_NAME, STORE_NAME } from '../labels'
import { layout, NODE, relatives } from '../graph'
import type { LineageRecord } from '../types'

export function recordTone(r: LineageRecord): 'leak' | 'ok' | 'held' | 'idle' {
  if (r.deletion_status === 'held') return 'held'
  if (r.verification_status === 'leaking') return 'leak'
  if (r.verification_status === 'clear') return 'ok'
  return 'idle'
}

export function LineageGraph({ records, selected, visible, onSelect }: {
  records: LineageRecord[]
  selected: string | null
  visible: Set<string>
  onSelect: (id: string | null) => void
}) {
  const { placed, width, height } = layout(records)
  const related = selected ? relatives(records, selected) : null
  const dim = (id: string) => !visible.has(id) || (related !== null && !related.has(id))
  const pad = 6

  return (
    <div className="graph-scroll" role="group" aria-label="Lineage graph. Select a record to trace it.">
      <div className="graph" style={{ width: width + pad * 2, height: height + pad * 2 }}>
        <svg width={width + pad * 2} height={height + pad * 2} aria-hidden="true">
          {records.flatMap((r) =>
            r.parent_ids.map((p) => {
              const from = placed.get(p)
              const to = placed.get(r.record_id)
              if (!from || !to) return null
              const x1 = from.x + NODE.width + pad
              const y1 = from.y + NODE.height / 2 + pad
              const x2 = to.x + pad
              const y2 = to.y + NODE.height / 2 + pad
              const bend = Math.min(60, (x2 - x1) * 0.6)
              const on = related?.has(p) && related.has(r.record_id)
              return (
                <path
                  key={`${p}-${r.record_id}`}
                  d={`M${x1} ${y1}C${x1 + bend} ${y1} ${x2 - bend} ${y2} ${x2} ${y2}`}
                  className={on ? 'on' : dim(p) || dim(r.record_id) ? 'off' : ''}
                />
              )
            }),
          )}
        </svg>
        {[...placed.values()].map(({ record: r, x, y }) => {
          const tone = recordTone(r)
          return (
            <button
              key={r.record_id}
              className={`node ${tone}${dim(r.record_id) ? ' dim' : ''}${r.source_id === 'untracked' ? ' untracked' : ''}`}
              style={{ left: x + pad, top: y + pad, width: NODE.width, height: NODE.height }}
              aria-pressed={selected === r.record_id}
              aria-label={`${STORE_NAME[r.store]}, ${r.kind}. ${STATUS_NAME[r.deletion_status]}. ${STATUS_NAME[r.verification_status]}.${r.action ? ` Method: ${ACTION_NAME[r.action]}.` : ''}`}
              onClick={() => onSelect(selected === r.record_id ? null : r.record_id)}
            >
              <i className={tone === 'leak' ? 'recoverable' : tone === 'held' ? 'held' : tone === 'ok' ? 'gone' : 'idle'} aria-hidden="true" />
              <span>
                <b>{STORE_NAME[r.store]}</b>
                <small>{r.kind}</small>
              </span>
            </button>
          )
        })}
      </div>
    </div>
  )
}
