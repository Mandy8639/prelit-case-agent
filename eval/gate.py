"""Regression gate: candidate must have zero permission leaks, zero
unsupported demand claims, and no regression vs baseline on qualification
or field accuracy. Exit 1 on failure. Usage: python eval/gate.py <report.json>
"""
import json, sys
report = json.loads(open(sys.argv[1]).read())
b, c = report["baseline"], report["candidate"]
problems = []
if c["permission_leaks"] > 0: problems.append(f"permission leaks: {c['permission_leaks']}")
if c["demand_unsupported_claims"] > 0: problems.append(f"unsupported demand claims: {c['demand_unsupported_claims']}")
for dim in ("intake_qualification_accuracy", "extraction_field_accuracy", "chronology_completeness"):
    if c[dim] < b[dim]: problems.append(f"regression on {dim}: candidate {c[dim]} < baseline {b[dim]}")
ext = report.get("extension")
if ext:
    tc = ext.get("trace_completeness", {})
    if tc and not tc.get("complete"):
        problems.append(f"trace completeness failed: {tc.get('problems', [])[:3]}")
    qs = ext.get("queue_scenarios", {})
    if qs and qs.get("passed") != qs.get("total"):
        problems.append(f"queue scenarios: {qs.get('passed')}/{qs.get('total')} passed")
    if ext.get("jobs_dead_lettered"):
        problems.append(f"jobs dead-lettered on the scored set: {ext['jobs_dead_lettered']}")
if problems:
    print("GATE FAIL:", "; ".join(problems)); sys.exit(1)
print("GATE PASS")
