"""Regression gate for the clinical-abstraction frozen eval.

Hard-fail standards (the clinical analogues of the case gate's zero
permission leaks / zero unsupported demand claims): zero fabricated
fills, groundedness 1.0, no missed adjudication disagreements, no
missed fabricated-support rejections, per-variable accuracy 1.0 on the
frozen set, complete traces, no dead-lettered jobs. Exit 1 on failure.
Usage: python eval/clinical_gate.py <clinical_report.json>
"""
import json, sys
report = json.loads(open(sys.argv[1]).read())
c = report["cohort"]
problems = []
if c["fabricated_fills"] > 0:
    problems.append(f"fabricated fills: {c['fabricated_fills']}")
if c["groundedness"] < 1.0:
    problems.append(f"groundedness: {c['groundedness']} ({c['grounded_checks']})")
if c["missed_disagreements"]:
    problems.append(f"missed disagreements: {c['missed_disagreements']}")
if c["missed_fabrications"]:
    problems.append(f"missed fabrications: {c['missed_fabrications']}")
for var, pv in c["per_variable"].items():
    if pv["accuracy"] < 1.0:
        problems.append(f"{var} accuracy: {pv['accuracy']} ({pv['correct']}/{pv['instances']})")
ext = report.get("extension", {})
tc = ext.get("trace_completeness", {})
if tc and not tc.get("complete"):
    problems.append(f"trace completeness failed: {tc.get('problems', [])[:3]}")
if ext.get("jobs_dead_lettered"):
    problems.append(f"jobs dead-lettered: {ext['jobs_dead_lettered']}")
if problems:
    print("CLINICAL GATE FAIL:", "; ".join(problems))
    sys.exit(1)
print("CLINICAL GATE PASS")
