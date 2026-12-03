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
if problems:
    print("GATE FAIL:", "; ".join(problems)); sys.exit(1)
print("GATE PASS")
