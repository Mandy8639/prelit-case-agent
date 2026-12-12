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
  const ext = rep.extension
  return (<section><h2>{title}</h2>
    <p>Dataset <b>{rep.dataset_id}</b> v{rep.dataset_version} — {rep.cases} scored cases — sha256 <code>{rep.dataset_hash}</code></p>
    <table border={1} cellPadding={6}><thead><tr><th>Dimension</th><th>Baseline</th><th>Candidate</th></tr></thead>
    <tbody>{dims(rep).map(r => <tr key={r[0]}><td>{r[0]}</td><td>{r[1]}</td><td>{r[2]}</td></tr>)}</tbody></table>
    {ext && (<><h3>Execution layer (candidate, via state-machine worker queue)</h3>
    <table border={1} cellPadding={6}><tbody>
      <tr><td>Jobs completed / dead-lettered</td><td>{ext.jobs_completed} / {ext.jobs_dead_lettered}</td></tr>
      <tr><td>Stage effects applied (idempotency-keyed)</td><td>{ext.stage_effects_applied}</td></tr>
      <tr><td>Trace completeness</td><td>{ext.trace_completeness.checked} stage traces checked — complete: {String(ext.trace_completeness.complete)}</td></tr>
      <tr><td>Queue scenarios (retry / crash-recovery / dead-letter)</td><td>{ext.queue_scenarios.passed}/{ext.queue_scenarios.total} passed</td></tr>
    </tbody></table></>)}
    <h3>Routing / observability (candidate)</h3>
    <table border={1} cellPadding={6}><thead><tr><th>Stage</th><th>Tier</th><th>Model</th><th>Runs</th><th>Avg latency ms</th><th>Avg nominal cost USD</th></tr></thead>
    <tbody>{Object.entries(rep.routing_observability).map(([stage, s]: any) =>
      <tr key={stage}><td>{stage}</td><td>{s.tier}</td><td>{s.model}</td><td>{s.runs}</td><td>{s.avg_latency_ms}</td><td>{s.avg_cost_usd}</td></tr>)}</tbody></table>
  </section>)
}

function ExecutionLayer({ snap }: { snap: any }) {
  const qr = snap.queue_run, ext = snap.extension
  if (!qr || !ext) return null
  return (<section><h2>Execution layer — state machine, traces, prompts, platform config</h2>
    <p>Sample case <b>{qr.case_id}</b> executed through the worker queue — final state <b>{qr.final_state}</b>,
    {qr.effects_applied} stage effects applied under idempotency keys.</p>
    <h3>State transitions</h3>
    <p>{qr.transitions.map((t: any, i: number) => <span key={i}>{t.from_state || '∅'} → <b>{t.to_state}</b>{i < qr.transitions.length - 1 ? ' · ' : ''}</span>)}</p>
    <h3>Per-stage traces</h3>
    <table border={1} cellPadding={6}><thead><tr><th>Stage</th><th>Provider</th><th>Model</th><th>Prompt</th><th>Input hash</th><th>Outcome</th></tr></thead>
    <tbody>{qr.traces.map((t: any, i: number) => <tr key={i}><td>{t.stage}</td><td>{t.provider}</td><td>{t.model}</td>
      <td>{t.prompt_id ? `${t.prompt_id} v${t.prompt_version}` : '—'}</td><td><code>{(t.input_hash || '').slice(0, 12)}…</code></td><td>{t.outcome}</td></tr>)}</tbody></table>
    <h3>Prompt registry (versioned artifacts)</h3>
    <table border={1} cellPadding={6}><thead><tr><th>Prompt</th><th>Version</th><th>Stage</th><th>sha256</th></tr></thead>
    <tbody>{ext.prompt_registry.map((p: any) => <tr key={p.prompt_id}><td>{p.prompt_id}</td><td>{p.version}</td><td>{p.stage}</td><td><code>{p.hash.slice(0, 12)}…</code></td></tr>)}</tbody></table>
    <h3>Platform config (managed-platform pattern, local provider)</h3>
    <p>Provider <b>{ext.platform.provider}</b> · config v{ext.platform.version} · models {ext.platform.models.join(', ')} ·
    agents {ext.platform.agents.join(', ')} · grounding required: {String(ext.platform.grounding_required)} ·
    vector index {ext.platform.vector_index}. Local emulation of the platform shape — no cloud AI API is called.</p>
  </section>)
}

function ContractReview({ snap }: { snap: any }) {
  const c = snap.contracts
  if (!c) return null
  const rep = c.report, roll = c.rollup.portfolio
  return (<section><h2>Contract review - playbook-driven clause review (synthetic contracts)</h2>
    <p>A second document mode: synthetic MSA / NDA / DPA contracts are segmented into clauses,
    each clause is checked against a fictional customer's playbook, deviations are flagged with
    verbatim citations, and redline suggestions are proposed behind a human-approval hold -
    never auto-applied. Corpus sha256 <code>{rep.corpus_hash}</code> · labels sha256 <code>{rep.labels_hash}</code> ·
    playbook sha256 <code>{rep.playbook_hash}</code> (labels hand-written and hash-locked before the engine ran).</p>
    <table border={1} cellPadding={6}><thead><tr><th>Frozen eval dimension</th><th>Result</th></tr></thead>
    <tbody>
      <tr><td>Clause extraction precision / recall</td><td>{rep.clause_extraction.precision} / {rep.clause_extraction.recall} ({rep.clause_extraction.tp} clauses)</td></tr>
      <tr><td>Deviation detection precision / recall</td><td>{rep.deviation_detection.precision} / {rep.deviation_detection.recall} ({rep.deviation_detection.tp} planted deviations)</td></tr>
      <tr><td>False flags on clean contracts</td><td>{rep.false_flags_on_clean_contracts} across {rep.clean_contracts} clean contracts</td></tr>
      <tr><td>Citation verification (verbatim in source)</td><td>{rep.citation_verification.verified}/{rep.citation_verification.total}</td></tr>
      <tr><td>Redline appropriateness vs labeled edits</td><td>{rep.redline_appropriateness.appropriate}/{rep.redline_appropriateness.checked}</td></tr>
      <tr><td>Obligation extraction precision / recall</td><td>{rep.obligations.precision} / {rep.obligations.recall} ({rep.obligations.tp} obligations)</td></tr>
      <tr><td>Approval gate - unapproved applies</td><td>{rep.approval_gate.unapproved_applies} (held CLM pushes blocked: {rep.approval_gate.held_pushes_blocked}/{rep.approval_gate.proposals_total})</td></tr>
    </tbody></table>
    <h3>Portfolio roll-up</h3>
    <p>{roll.contracts_reviewed} contracts reviewed · {roll.total_deviations} deviations
    (high {roll.deviations_by_severity.high}, medium {roll.deviations_by_severity.medium},
    low {roll.deviations_by_severity.low}) · {roll.clean_contracts} clean · {roll.total_obligations} obligations extracted.</p>
    {c.reviews.map((r: any) => (<article key={r.contract_id} style={{ border: '1px solid #ccc', padding: 12, marginBottom: 12 }}>
      <h3>{r.contract_id} - {r.kind}</h3>
      <p>{Object.values(r.parties).join(' · ')} · {r.clauses_reviewed} clauses reviewed ·
      deviations {r.deviations.length} · redline proposals held for approval: {r.proposals_held} ·
      obligations {r.obligations.length}</p>
      {r.deviations.length > 0 && (<table border={1} cellPadding={6}><thead><tr><th>Severity</th><th>Rule</th><th>Citation (verbatim)</th></tr></thead>
      <tbody>{r.deviations.map((d: any, i: number) => <tr key={i}><td>{d.severity}</td><td>{d.rule_id}</td><td>{d.citation}</td></tr>)}</tbody></table>)}
      {r.obligations.length > 0 && (<p>Obligations: {r.obligations.map((o: any) => `${o.actor} - ${o.action} (${o.when})`).join(' · ')}</p>)}
    </article>))}
  </section>)
}

function ClinicalAbstraction({ snap }: { snap: any }) {
  const rep = snap.clinical, samples = snap.clinical_samples
  if (!rep || !samples) return null
  const c = rep.cohort, ext = rep.extension
  return (<section><h2>Clinical-abstraction mode — longitudinal records, adjudicated ground truth</h2>
    <p>The case pipeline's extraction discipline applied to clinical abstraction: longitudinal synthetic
    patient records (multi-visit clinic notes, exam notes, MRI reports, referral summaries) abstracted into
    structured specialty variables, every value grounded in a verbatim source span, unsupported variables
    abstained, and two simulated abstractors' disagreements resolved by an adjudicator whose log is kept.
    <b> {rep.panel}</b></p>
    <p>Dataset <b>{rep.dataset_id}</b> v{rep.dataset_version} — {rep.cases} patients — sha256 <code>{rep.dataset_hash}</code> —
    executed through the worker queue (abstract → adjudicate): {ext.jobs_completed} jobs completed, {ext.stage_effects_applied} stage
    effects, trace completeness {ext.trace_completeness.checked} traces checked, complete: {String(ext.trace_completeness.complete)}.</p>
    <h3>Per-variable cohort accuracy</h3>
    <table border={1} cellPadding={6}><thead><tr><th>Variable</th><th>Accuracy</th><th>Gold supported</th><th>Gold unsupported</th><th>Abstained</th><th>Fabricated fills</th></tr></thead>
    <tbody>{Object.entries(c.per_variable).map(([v, pv]: any) =>
      <tr key={v}><td>{v}</td><td>{pv.accuracy} ({pv.correct}/{pv.instances})</td><td>{pv.gold_supported}</td><td>{pv.gold_unsupported}</td><td>{pv.abstained}</td><td>{pv.fabricated_fills}</td></tr>)}</tbody></table>
    <p>Groundedness (every supported output re-verified against its cited source): <b>{c.groundedness}</b> ({c.grounded_checks}) ·
    disagreements logged: <b>{c.disagreements_logged}</b> · fabricated summary claims rejected: <b>{c.fabrications_caught}/{c.fabrications_expected}</b> ·
    fabricated fills: <b>{c.fabricated_fills}</b>.</p>
    {samples.map((s: any) => (<article key={s.case_id} style={{ border: '1px solid #ccc', padding: 12, marginBottom: 12 }}>
      <h3>{s.case_id} — sample patient (reference date {s.reference_date}, job {s.final_state})</h3>
      <table border={1} cellPadding={6}><thead><tr><th>Variable</th><th>Adjudicated value</th><th>Source</th><th>Verbatim support</th></tr></thead>
      <tbody>{Object.entries(s.variables).map(([v, e]: any) =>
        <tr key={v}><td>{v}</td><td>{e.status === 'supported' ? String(e.value) : <i>unsupported — abstained</i>}</td>
        <td>{e.source_doc || '—'}</td><td>{e.excerpt || e.reason || '—'}</td></tr>)}</tbody></table>
      <h4>Adjudication log ({s.adjudication_log.length} disagreement{s.adjudication_log.length === 1 ? '' : 's'})</h4>
      {s.adjudication_log.length === 0 ? <p>None — the abstractors agreed on every variable.</p> :
      <table border={1} cellPadding={6}><thead><tr><th>Variable</th><th>Abstractor A</th><th>Abstractor B</th><th>Resolution</th><th>Reason</th></tr></thead>
      <tbody>{s.adjudication_log.map((e: any, i: number) =>
        <tr key={i}><td>{e.variable}</td><td>{String(e.abstractor_a.value)}</td><td>{String(e.abstractor_b.value)}</td>
        <td>{String(e.resolution)}{e.rejected_unverified ? ' — unverified claim rejected' : ''}</td><td>{e.reason}</td></tr>)}</tbody></table>}
    </article>))}
  </section>)
}

function Underwriting({ snap }: { snap: any }) {
  const rep = snap.underwriting, samples = snap.underwriting_samples
  if (!rep || !samples) return null
  const money = (c: number) => (c / 100).toLocaleString('en-US', { style: 'currency', currency: 'USD' })
  return (<section><h2>Underwriting Packet mode — MCA intake, human-decided</h2>
    <p>The same extraction discipline applied to merchant-cash-advance underwriting: a synthetic application
    plus three months of synthetic bank statements become a recommendation packet for a named human
    underwriter. Every field carries a verbatim source excerpt; statements must reconcile internally or the
    packet BLOCKs; a missing statement month HOLDs the packet with no revenue figure produced; cash-flow
    features (deposits, average daily balance, negative / NSF days, existing-MCA stacking) are computed
    deterministically. The agent proposes — it never approves. The CRM is a stand-in and email is
    draft-only behind the gate. <b>{rep.notice}</b></p>
    <p>Dataset <b>{rep.dataset_id}</b> v{rep.dataset_version} — {rep.cases} frozen cases — sha256 <code>{rep.dataset_hash}</code> —
    passed <b>{rep.passed}/{rep.cases}</b> · false READY packets: <b>{rep.false_ready}</b>.</p>
    <table border={1} cellPadding={6}><thead><tr><th>Case</th><th>Result</th><th>Detail</th></tr></thead>
    <tbody>{Object.entries(rep.per_case).map(([cid, r]: any) =>
      <tr key={cid}><td>{cid}</td><td>{r.passed ? 'PASS' : 'FAIL'}</td>
      <td>{r.detail.status || r.detail.recommendation || (r.problems || []).join('; ') || '—'}</td></tr>)}</tbody></table>
    {Object.entries(samples).map(([cid, p]: any) => (<article key={cid} style={{ border: '1px solid #ccc', padding: 12, marginBottom: 12 }}>
      <h3>{cid} — sample packet ({p.status})</h3>
      <p>{p.narrative || 'No narrative: the packet is held before features are computed.'}</p>
      {p.features ? <p>Mean monthly deposits <b>{money(p.features.mean_monthly_deposits)}</b> · mean ADB <b>{money(p.features.mean_average_daily_balance)}</b> ·
      negative days <b>{p.features.negative_days}</b> · NSF days <b>{p.features.nsf_days}</b> · MCA debits <b>{money(p.features.mca_debit_total)}</b> ·
      recommendation <b>{p.recommendation.call}</b></p> : null}
      {p.flags.length ? <p>Flags: {p.flags.map((f: any) => f.type).join(', ')}</p> : null}
    </article>))}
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
    <p>Document-intake → structured extraction → human-approval hold → eval flywheel, run as a
    state-machine worker queue with per-stage tracing and versioned prompts. The document sets are
    personal-injury case files and the medical records / bills inside them (synthetic); the same loop —
    intake, Playwright portal retrieval (bundled SIMULATED portal), citation-checked extraction,
    approval-gated drafting — is the document-automation pattern this pipeline proves. A second mode,
    clinical abstraction over longitudinal synthetic patient records, runs on the same queue below.
    <b> All data synthetic. Stub mode, $0.</b></p>
    <EvalTable title="Frozen eval — dataset v1" rep={snap.eval_v1} />
    <section><h2>Flywheel v1 → v2</h2>
      <p>{snap.flywheel.derived.length} operator-reviewed v1 failures became regression cases
      ({snap.flywheel.derived.map((d: any) => d.new_case).join(', ')}). Fix: {snap.flywheel.fix}.
      v1 hash <code>{snap.flywheel.v1_hash}</code> → v2 hash <code>{snap.flywheel.v2_hash}</code>.</p>
    </section>
    <EvalTable title="Frozen eval — dataset v2 (after flywheel)" rep={snap.eval_v2} />
    <EvalTable title="Frozen eval — dataset v3 (queue execution + tracing + platform config)" rep={snap.eval_v3} />
    <ClinicalAbstraction snap={snap} />
    <Underwriting snap={snap} />
    <ExecutionLayer snap={snap} />
    <ContractReview snap={snap} />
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
