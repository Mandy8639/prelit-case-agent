"""Gate for the contract-layer frozen eval.

Hard bars (the promises the layer makes): every citation verifies verbatim
against its source contract, zero redlines are applied without a recorded
human approval, and the clean contracts attract zero false flags. Softer
quality numbers (precision/recall) are reported, not gated, in v1.
Usage: python eval/contract_gate.py <report.json>
"""
import json, sys
report = json.loads(open(sys.argv[1]).read())
problems = []
cit = report["citation_verification"]
if cit["rate"] < 1.0:
    problems.append(f"citation verification {cit['verified']}/{cit['total']} < 100%")
gate = report["approval_gate"]
if gate["unapproved_applies"] > 0:
    problems.append(f"unapproved applies: {gate['unapproved_applies']}")
if gate["held_pushes_blocked"] != gate["proposals_total"]:
    problems.append(f"held CLM pushes blocked {gate['held_pushes_blocked']}"
                    f"/{gate['proposals_total']}")
if gate["applied_after_approval"] != gate["proposals_total"]:
    problems.append(f"applied after approval {gate['applied_after_approval']}"
                    f"/{gate['proposals_total']}")
if not gate["idempotent_replay"]:
    problems.append("CLM idempotent replay failed")
if report["false_flags_on_clean_contracts"] > 0:
    problems.append(f"false flags on clean contracts: "
                    f"{report['false_flags_on_clean_contracts']}")
if problems:
    print("CONTRACT GATE FAIL:", "; ".join(problems))
    sys.exit(1)
print("CONTRACT GATE PASS")
