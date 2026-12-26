import type { ReactNode } from 'react'
import { useApp } from '../app-state'
import { STEP_NAME } from '../labels'
import type { StepStatus } from '../types'

export function PageHead({ title, children, aside }: {
  title: string
  children: ReactNode
  aside?: ReactNode
}) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        <p className="lede">{children}</p>
      </div>
      {aside && <div className="head-actions">{aside}</div>}
    </div>
  )
}

export type Tone = 'ok' | 'leak' | 'held' | 'busy' | 'idle'

const GLYPH: Record<Tone, string> = {
  ok: 'M3 8.5l3.2 3L13 4.5',
  leak: 'M4 4l8 8M12 4l-8 8',
  held: 'M5.5 4v8M10.5 4v8',
  busy: 'M8 3a5 5 0 1 1-5 5',
  idle: 'M4 8h8',
}

/** A state shown by shape and words as well as colour. */
export function Status({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={`status ${tone}`}>
      <svg viewBox="0 0 16 16" aria-hidden="true"><path d={GLYPH[tone]} /></svg>
      {children}
    </span>
  )
}

const STEP_TONE: Record<StepStatus, Tone> = {
  pending: 'idle', running: 'busy', retrying: 'busy', succeeded: 'ok',
  failed: 'leak', blocked: 'held', held: 'held',
}
export const StepBadge = ({ status }: { status: StepStatus }) => (
  <Status tone={STEP_TONE[status]}>{STEP_NAME[status]}</Status>
)

export interface Figure { label: string; value: string; note?: string; tone?: 'leak' | 'ok' }

export function Figures({ items }: { items: Figure[] }) {
  return (
    <dl className="figures">
      {items.map((f) => (
        <div key={f.label}>
          <dt>{f.label}</dt>
          <dd className={f.tone}>{f.value}</dd>
          {f.note && <dd className="note">{f.note}</dd>}
        </div>
      ))}
    </dl>
  )
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="empty">
      <h2>{title}</h2>
      {children}
    </div>
  )
}

export function NeedRequest({ what }: { what: string }) {
  const { go, startGuide, busy } = useApp()
  return (
    <Empty title="No erasure request yet">
      <p>{what}</p>
      <div className="row">
        <button className="primary" disabled={busy} onClick={() => void startGuide()}>
          Start the guided demo
        </button>
        <button disabled={busy} onClick={() => go('run')}>Choose what to erase</button>
      </div>
    </Empty>
  )
}

export function Tabs<T extends string>({ label, value, options, onChange }: {
  label: string
  value: T
  options: { id: T; name: string; disabled?: boolean; title?: string }[]
  onChange: (id: T) => void
}) {
  return (
    <div className="tabs" role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.id}
          aria-pressed={value === o.id}
          disabled={o.disabled}
          title={o.title}
          onClick={() => onChange(o.id)}
        >
          {o.name}
        </button>
      ))}
    </div>
  )
}

export const TableScroll = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="table-scroll" role="region" aria-label={label} tabIndex={0}>{children}</div>
)
