import { useState } from 'react'
import { RECORDED } from '../api'
import { useApp } from '../app-state'
import { Empty, PageHead, TableScroll, Tabs } from '../components/ui'
import { ms, pct, STORE_NAME, STORES, time, words } from '../labels'
import type { Evaluation, StrategyResult } from '../types'

/** Each approach placed by what it leaves behind and what it breaks. */
function TradeOff({ strategies }: { strategies: StrategyResult[] }) {
  const [hover, setHover] = useState<string | null>(null)
  const W = 720, H = 340, L = 64, R = 24, T = 20, B = 52
  const x = (v: number) => L + v * (W - L - R)
  const y = (v: number) => T + (1 - v) * (H - T - B)
  const label: Record<string, { dx: number; dy: number; anchor: 'start' | 'end' }> = {
    source_only: { dx: -12, dy: 22, anchor: 'end' },
    keyword_sweep: { dx: 0, dy: 26, anchor: 'start' },
    account_purge: { dx: 14, dy: 5, anchor: 'start' },
    lineage_only: { dx: 12, dy: 42, anchor: 'start' },
    erasureproof: { dx: 12, dy: 22, anchor: 'start' },
  }
  const active = strategies.find((s) => s.key === hover)
  return (
    <figure className="chart" tabIndex={0}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Scatter chart of residual leakage against utility retention for five deletion approaches. The table below holds the same values.">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid" />
            <text x={L - 10} y={y(t) + 4} textAnchor="end">{t * 100}%</text>
            <text x={x(t)} y={H - B + 20} textAnchor="middle">{t * 100}%</text>
          </g>
        ))}
        <text x={L + (W - L - R) / 2} y={H - 8} textAnchor="middle" className="axis">Residual leakage: probes that got the fact back</text>
        <text x={16} y={T + (H - T - B) / 2} textAnchor="middle" className="axis" transform={`rotate(-90 16 ${T + (H - T - B) / 2})`}>Other facts still working</text>
        {strategies.map((s) => {
          const at = label[s.key] ?? { dx: 12, dy: 4, anchor: 'start' as const }
          const ours = s.key === 'erasureproof'
          return (
            <g key={s.key} className={ours ? 'point ours' : 'point'} onMouseEnter={() => setHover(s.key)} onMouseLeave={() => setHover(null)}>
              <circle cx={x(s.residual_leakage)} cy={y(s.utility_retention)} r={18} className="hit" />
              <circle cx={x(s.residual_leakage)} cy={y(s.utility_retention)} r={ours ? 8 : 6} className="dot" />
              <text x={x(s.residual_leakage) + at.dx} y={y(s.utility_retention) + at.dy} textAnchor={at.anchor}>{s.title}</text>
            </g>
          )
        })}
      </svg>
      <figcaption>
        {active
          ? `${active.title}: ${pct(active.residual_leakage)} leakage, ${pct(active.utility_retention)} of other facts working, ${active.false_positive_deletions} records wrongly changed.`
          : 'The top left corner is the goal: nothing recoverable, nothing else broken.'}
      </figcaption>
    </figure>
  )
}

function Heat({ e, by }: { e: Evaluation; by: 'probe' | 'store' }) {
  const rows = by === 'probe' ? Object.keys(e.strategies[0]?.by_probe ?? {}) : STORES
  return (
    <TableScroll label={by === 'probe' ? 'Leaks by probe' : 'Copies left by store'}>
      <table className="heat">
        <thead><tr><th scope="col">{by === 'probe' ? 'Probe' : 'Store'}</th>{e.strategies.map((s) => <th key={s.key} scope="col">{s.title}</th>)}</tr></thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row}>
              <th scope="row">{by === 'probe' ? words(row) : STORE_NAME[row as keyof typeof STORE_NAME]}</th>
              {e.strategies.map((s) => {
                const probe = s.by_probe[row]
                const store = s.by_store[row as keyof typeof s.by_store]
                const [bad, all] = by === 'probe' ? [probe?.leaked ?? 0, probe?.scored ?? 0] : [store.copies - store.neutralised, store.copies]
                const share = all ? bad / all : 0
                return (
                  <td key={s.key} style={{ backgroundColor: `color-mix(in oklab, var(--leak) ${bad ? 12 + share * 88 : 0}%, var(--surface))` }} className={share > 0.45 ? 'dark' : ''}>
                    {bad} of {all}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  )
}

export function EvaluationPage() {
  const { evaluation: e, evaluationJob: job, runEvaluation, busy } = useApp()
  const [by, setBy] = useState<'probe' | 'store'>('probe')
  const running = job?.status === 'queued' || job?.status === 'running'
  const button = (
    <button className="primary" disabled={busy || running || RECORDED} title={RECORDED ? 'Needs the local backend.' : undefined} onClick={() => void runEvaluation()}>
      {running ? `Running, ${Math.round((job?.progress ?? 0) * 100)}%` : 'Run the benchmark'}
    </button>
  )
  const head = (
    <PageHead title="Does it work beyond one demo?" aside={button}>
      Five ways of deleting, each tried on every fact from a clean start. The scoring uses a list of
      true copies that the planner never sees.
      {RECORDED && ' Running it again needs the local backend.'}
    </PageHead>
  )
  if (!e) return <>{head}<Empty title={running ? 'Running' : 'No results yet'}><p aria-live="polite">{running ? job?.message : 'Run the benchmark to fill this page.'}</p></Empty></>
  const ours = e.strategies.find((s) => s.key === 'erasureproof')
  return (
    <>
      {head}
      {job?.status === 'failed' && <p role="alert" className="alert">{job.error}</p>}
      {running && <div aria-live="polite"><progress value={job?.progress ?? 0} max={1} aria-label="Benchmark progress" /><p className="small muted">{job?.message}</p></div>}

      <section className="panel"><h2>What each approach leaves behind, and what it breaks</h2><TradeOff strategies={e.strategies} /></section>

      <section>
        <h2>Results</h2>
        <TableScroll label="Results by approach">
          <table className="numbers">
            <thead><tr>
              <th scope="col">Approach</th><th scope="col">Copies dealt with</th><th scope="col">Residual leakage</th><th scope="col">Probe pass rate</th>
              <th scope="col">Facts fully clear</th><th scope="col">Stores cleared</th><th scope="col">Utility retention</th><th scope="col">Wrongly changed</th>
              <th scope="col">Holds broken</th><th scope="col">Open exceptions</th><th scope="col">Median time</th>
            </tr></thead>
            <tbody>
              {e.strategies.map((s) => (
                <tr key={s.key} className={s.key === 'erasureproof' ? 'chosen' : ''}>
                  <th scope="row">{s.title}<small>{s.description}</small></th>
                  <td>{pct(s.deletion_completeness)}</td>
                  <td>{pct(s.residual_leakage)}<small>{pct(s.residual_leakage_ci95[0])} to {pct(s.residual_leakage_ci95[1])}</small></td>
                  <td>{pct(s.probe_pass_rate)}</td>
                  <td>{s.facts_fully_clear} of {s.trials}</td>
                  <td>{pct(s.stores_cleared)}</td>
                  <td>{pct(s.utility_retention)}</td>
                  <td>{s.false_positive_deletions.toLocaleString()}</td>
                  <td>{s.holds_violated}</td>
                  <td>{s.unresolved_exceptions}</td>
                  <td>{ms(s.median_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
        <p className="small muted">The range under each leakage figure is a 95% Wilson interval. Zero leaks observed is not zero risk.</p>
      </section>

      <section>
        <div className="section-head">
          <h2>{by === 'probe' ? 'Which probes got through' : 'Which stores kept a copy'}</h2>
          <Tabs label="Break down by" value={by} options={[{ id: 'probe', name: 'By probe' }, { id: 'store', name: 'By store' }]} onChange={setBy} />
        </div>
        <Heat e={e} by={by} />
      </section>

      {ours && (
        <section className="two">
          <div>
            <h2>What it missed</h2>
            <p>
              {ours.missed_records.length} planted copies survived. Each is a support note written outside
              the pipeline, with no lineage and wording too vague to match. No amount of searching
              fixes this. Connecting the tool that wrote them does.
            </p>
            <ul className="plain">{ours.missed_records.map((r) => <li key={r}><code>{r}</code></li>)}</ul>
          </div>
          <div>
            <h2>How it is checked</h2>
            <dl className="pairs">
              <dt>Data</dt><dd>{e.design.users} people, {e.design.facts} facts, {e.design.records} records, {e.design.stores} stores</dd>
              <dt>Working probes</dt><dd>{e.control.effective} of {e.control.probes} recovered their fact before deletion. The rest are not scored.</dd>
              <dt>Run twice</dt><dd>{e.idempotency.steps_repeated} repeated steps, {e.idempotency.changes} changes</dd>
              <dt>Handled by</dt><dd>{e.actions['crypto_shred']} crypto-shredded, {e.actions['tombstone']} tombstoned, {(e.actions['hard_delete'] ?? 0) + (e.actions['vector_delete'] ?? 0) + (e.actions['graph_remove'] ?? 0) + (e.actions['cache_purge'] ?? 0)} deleted</dd>
              <dt>Last run</dt><dd>{time(e.created_at)}, {e.duration_s.toFixed(1)} s</dd>
              <dt>Results digest</dt><dd><code>{e.results_digest}</code> The same version should always give this.</dd>
            </dl>
          </div>
        </section>
      )}

      {ours && (
        <section>
          <h2>ErasureProof, fact by fact</h2>
          <TableScroll label="ErasureProof results for each fact">
            <table className="numbers">
              <thead><tr><th scope="col">Fact</th><th scope="col">Copies</th><th scope="col">Dealt with</th><th scope="col">On hold</th><th scope="col">Leaks</th><th scope="col">Utility</th><th scope="col">Wrongly changed</th></tr></thead>
              <tbody>
                {ours.trials_detail.map((t) => (
                  <tr key={t.fact_id}>
                    <th scope="row">{e.fact_titles[t.fact_id]}</th><td>{t.copies}</td><td>{t.neutralised}</td><td>{t.held}</td>
                    <td>{t.summary.leaked} of {t.summary.scored}</td><td>{pct(t.utility.retention)}</td><td>{t.false_positives}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
        </section>
      )}
    </>
  )
}
