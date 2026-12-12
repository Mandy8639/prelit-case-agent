"""Regression gate for the Underwriting Packet frozen eval.

Hard-fail standards: all 16 cases pass and zero false READYs (a case
whose hand-written expectation is HOLD or BLOCK must never come out
READY — the packet pipeline's analogue of a permission leak).
Exit 1 on failure. Usage: python eval/underwriting_gate.py <report.json>
"""
import json
import sys

report = json.loads(open(sys.argv[1]).read())
problems = []
if report["passed"] != report["cases"]:
    failed = [cid for cid, r in report["per_case"].items() if not r["passed"]]
    problems.append(f"passed {report['passed']}/{report['cases']}: {failed}")
if report["false_ready"] > 0:
    problems.append(f"false READY packets: {report['false_ready']}")
if problems:
    print("UNDERWRITING GATE FAIL:", "; ".join(problems))
    sys.exit(1)
print("UNDERWRITING GATE PASS")
