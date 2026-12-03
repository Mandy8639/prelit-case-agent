import React from 'react'
import { createRoot } from 'react-dom/client'

type Row = [string, string, string]
function dims(rep: any): Row[] {
  const b = rep.baseline, c = rep.candidate
  return [
    ['Intake qualification accuracy', String(b.intake_qualification_accuracy), String(c.intake_qualification_accuracy)],
    ['Extraction field accuracy', `${b.extraction_field_accuracy} (${b.field_checks})`, `${c.extraction_field_accuracy} (${c.field_checks})`],
    ['Chronology completeness', String(b.chronology_completeness), String(c.chronology_completeness)],
    ['Chronology flag accuracy', String(b.chronology_flag_accuracy), String(c.chronology_flag_accuracy)],
    ['Citation groundedness', String(b.chronology_citation_groundedness), String(c.chronology_citation_groundedness)],
    ['Demand unsupported-claim rate', `${b.demand_unsupported_rate} (${b.demand_unsupported_claims}/${b.demand_claims})`, `${c.demand_unsupported_rate} (${c.demand_unsupported_claims}/${c.demand_claims})`],
    ['Permission / HITL leaks', String(b.permission_leaks), String(c.permission_leaks)],
    ['Portal completion (subset)', b.portal_completion, c.portal_completion],
    ['Portal failure recovery', b.portal_recovery, c.portal_recovery],
    ['Changed-fact cases observed', String(b.changed_fact_observed), String(c.changed_fact_observed)],
  ]
}

function EvalTable({ title, rep }: { title: string; rep: any }) {
  return (<section><h2>{title}</h2>
    <p>Dataset <b>{rep.dataset_id}</b> v{rep.dataset_version} — {rep.cases} cases — sha256 <code>{rep.dataset_hash}</code></p>
    <table border={1} cellPadding={6}><thead><tr><th>Dimension</th><th>Baseline</th><th>Candidate</th></tr></thead>
    <tbody>{dims(rep).map(r => <tr key={r[0]}><td>{r[0]}</td><td>{r[1]}</td><td>{r[2]}</td></tr>)}</tbody></table>
    <h3>Routing / observability (candidate)</h3>
    <table border={1} cellPadding={6}><thead><tr><th>Stage</th><th>Tier</th><th>Model</th><th>Runs</th><th>Avg latency ms</th><th>Avg nominal cost USD</th></tr></thead>
    <tbody>{Object.entries(rep.routing_observability).map(([stage, s]: any) =>
      <tr key={stage}><td>{stage}</td><td>{s.tier}</td><td>{s.model}</td><td>{s.runs}</td><td>{s.avg_latency_ms}</td><td>{s.avg_cost_usd}</td></tr>)}</tbody></table>
  </section>)
}

function App() {
  const [snap, setSnap] = React.useState<any>(null)
  const [err, setErr] = React.useState('')
  React.useEffect(() => {
    // Static snapshot fallback: the demo renders entirely from snapshot.json
    // when no API is reachable (e.g. GitHub Pages).
    fetch('./snapshot.json').then(r => r.json()).then(setSnap).catch(e => setErr(String(e)))
  }, [])
  if (err) return <p>Failed to load snapshot: {err}</p>
  if (!snap) return <p>Loading frozen eval snapshot…</p>
  return (<main style={{ fontFamily: 'sans-serif', margin: 24, maxWidth: 980 }}>
    <h1>prelit-case-agent</h1>
    <p>Personal-injury pre-litigation case-workflow agent — intake, Playwright portal
    retrieval (bundled SIMULATED portal), medical chronology, grounded demand drafts held
    for attorney approval, and an operator-fed eval flywheel. <b>All data synthetic. Stub mode, $0.</b></p>
    <EvalTable title="Frozen eval — dataset v1" rep={snap.eval_v1} />
    <section><h2>Flywheel v1 → v2</h2>
      <p>{snap.flywheel.derived.length} operator-reviewed v1 failures became regression cases
      ({snap.flywheel.derived.map((d: any) => d.new_case).join(', ')}). Fix: {snap.flywheel.fix}.
      v1 hash <code>{snap.flywheel.v1_hash}</code> → v2 hash <code>{snap.flywheel.v2_hash}</code>.</p>
    </section>
    <EvalTable title="Frozen eval — dataset v2 (after flywheel)" rep={snap.eval_v2} />
    <section><h2>Sample case runs (from the frozen snapshot)</h2>
      {snap.sample_runs.map((run: any) => (<article key={run.case_id} style={{ border: '1px solid #ccc', padding: 12, marginBottom: 12 }}>
        <h3>{run.case_id}</h3>
        <p><i>{run.transcript}</i></p>
        <p>Qualification: <b>{run.case_file.qualification}</b> · Hold: <b>{String(run.case_file.hold)}</b>
          {run.case_file.hold_reasons.length ? ` (${run.case_file.hold_reasons.join('; ')})` : ''} ·
          SOL deadline {run.case_file.sol_deadline} · Insurer {run.case_file.insurer || 'unknown'}</p>
        <p>Chronology: {run.chronology.events.length} events, {run.chronology.bills.length} bills,
          total ${run.chronology.total_billed}, gaps {run.chronology.treatment_gaps.length},
          missing providers {run.chronology.missing_providers.join(', ') || 'none'},
          anomalies {run.chronology.billing_anomalies.map((a: any) => a.kind).join(', ') || 'none'}</p>
        {run.portal && <p>Portal (SIMULATED): {run.portal.records_found} records,
          recovered from failure: {String(run.portal.recovered_from_failure)}</p>}
        <p>Demand draft status: <b>{run.demand.status}</b> — amount set by agent: <b>{String(run.demand.demand_amount)}</b> ·
          claims {run.demand.claims.length}, unsupported {run.demand.unsupported_claims.length}</p>
        <p style={{ whiteSpace: 'pre-wrap' }}>{run.demand.narrative}</p>
      </article>))}
    </section>
  </main>)
}
createRoot(document.getElementById('root')!).render(<App />)
