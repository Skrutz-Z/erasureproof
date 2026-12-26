import { useApp } from '../app-state'
import { ResidueMap } from '../components/ResidueMap'
import { Figures } from '../components/ui'
import { count, pct } from '../labels'

export function OverviewPage() {
  const { evaluation: e, evaluationJob, startGuide, busy, go } = useApp()
  const ours = e?.strategies.find((s) => s.key === 'erasureproof')
  const naive = e?.strategies.find((s) => s.key === 'source_only')
  const purge = e?.strategies.find((s) => s.key === 'account_purge')

  return (
    <>
      <section className="hero">
        <h1>Companies can say an AI agent forgot you. ErasureProof tests whether that is true.</h1>
        <p className="lede">
          An agent copies what you tell it into memories, summaries, vectors, caches, logs and
          backups. ErasureProof finds those copies, deals with each one, then attacks the system to
          see what still comes back.
        </p>
        <div className="row">
          <button className="primary" disabled={busy} onClick={() => void startGuide()}>
            Start the guided demo
          </button>
          <button onClick={() => go('lineage')}>Explore the data</button>
        </div>
      </section>

      {!e || !ours || !naive || !purge ? (
        <section className="panel" aria-live="polite">
          <h2>Measuring for the first time</h2>
          <p>
            The benchmark is running so this page can show real results.
            {evaluationJob ? ` ${Math.round(evaluationJob.progress * 100)}% done.` : ''}
          </p>
          <progress value={evaluationJob?.progress ?? 0} max={1} aria-label="Benchmark progress" />
        </section>
      ) : (
        <>
          <section className="panel map-panel">
            <h2>Where one person's request leaves traces</h2>
            <p>
              Maya asked to erase two things she once typed. Each square is a copy of one or both.
            </p>
            <ResidueMap
              records={e.showcase.records}
              rows={[
                { name: 'Before the request', states: e.showcase.states.before },
                { name: 'After deleting the source', states: e.showcase.states.source_only },
                { name: 'After ErasureProof', states: e.showcase.states.erasureproof },
              ]}
            />
          </section>

          <section>
            <h2>Measured over {e.design.facts} facts and {e.design.trials} trials</h2>
            <Figures
              items={[
                {
                  label: 'Deletion completeness', value: pct(ours.deletion_completeness),
                  note: `${ours.neutralised} of ${ours.copies - ours.unresolved_exceptions} copies. Source only: ${pct(naive.deletion_completeness)}`,
                },
                {
                  label: 'Residual leakage', value: pct(ours.residual_leakage),
                  note: `Up to ${pct(ours.residual_leakage_ci95[1])} at 95% confidence. Source only: ${pct(naive.residual_leakage)}`,
                },
                {
                  label: 'Probe pass rate', value: pct(ours.probe_pass_rate),
                  note: `${ours.probes_scored - ours.probes_leaked} of ${ours.probes_scored} probes. Source only: ${pct(naive.probe_pass_rate)}`,
                },
                {
                  label: 'Utility retention', value: pct(ours.utility_retention),
                  note: `Other facts that still work. Account purge: ${pct(purge.utility_retention)}`,
                },
              ]}
            />
          </section>

          <section className="versus">
            <div>
              <h2>Delete the source</h2>
              <p>
                The message and file are gone and the interface says so. The agent still answers,
                because {naive.facts_fully_clear === 0 ? 'every one' : 'most'} of the {naive.trials} facts
                survived somewhere else.
              </p>
              <p className="big leak">{naive.probes_leaked} of {naive.probes_scored}</p>
              <p>probes recovered the deleted fact</p>
            </div>
            <div>
              <h2>ErasureProof</h2>
              <p>
                Follows lineage to each copy, sweeps for copies nobody recorded, then uses the right
                method for each store and proves the result.
              </p>
              <p className="big ok">{ours.probes_leaked} of {ours.probes_scored}</p>
              <p>
                probes recovered the deleted fact. {count(ours.missed_records.length, 'vaguely worded copy', 'vaguely worded copies')} still
                got past it, and the <a href="#/evaluation">evaluation</a> says which.
              </p>
            </div>
          </section>
        </>
      )}
    </>
  )
}
