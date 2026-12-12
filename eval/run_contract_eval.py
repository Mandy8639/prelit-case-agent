"""Frozen eval for the contract-intelligence layer.

Scores the deterministic review engine against the hand-written labels in
data/contracts_labels_v1.json (authored before the engine, hash-locked;
this runner never edits them). Metrics: clause extraction P/R, deviation
detection P/R, false flags on the clean contracts, citation verification
(every citation must appear verbatim in the source contract), redline
appropriateness against the labeled expected edits, obligation P/R, and
the approval gate (zero unapproved applies, exercised three ways: render
with no approvals, CLM push of a held proposal, CLM push after approval).

Usage: python eval/run_contract_eval.py --out eval/report_contracts_v1.json
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from prelit.registry import load_dataset, content_hash, Dataset, DatasetError

def load_labels(path: str) -> Dataset:
    """Labels key their cases by contract_id, not id; same hash discipline."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = raw["cases"]
    ids = [c["contract_id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise DatasetError("duplicate contract ids in labels")
    computed = content_hash(cases)
    if raw.get("content_hash") and raw["content_hash"] != computed:
        raise DatasetError(f"labels hash mismatch: {raw['content_hash']} vs {computed}")
    return Dataset(raw["dataset_id"], raw["version"], cases,
                   bool(raw.get("synthetic", True)), raw.get("reference_date", ""),
                   computed)
from prelit.contracts.playbook import load_playbook
from prelit.contracts.review import review_contract, build_rollup
from prelit.contracts.approval import ApprovalBook, render_redlined, ApprovalError
from prelit.contracts.clm import MockCLMAdapter

def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()

def pr(tp: int, fp: int, fn: int) -> dict:
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": round(tp / (tp + fp), 4) if tp + fp else 1.0,
            "recall": round(tp / (tp + fn), 4) if tp + fn else 1.0}

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=str(ROOT / "data" / "contracts_v1.json"))
    ap.add_argument("--labels", default=str(ROOT / "data" / "contracts_labels_v1.json"))
    ap.add_argument("--playbook", default=str(ROOT / "data" / "playbook_v1.json"))
    ap.add_argument("--out", default=str(ROOT / "eval" / "report_contracts_v1.json"))
    args = ap.parse_args()

    pb = load_playbook(args.playbook)
    corpus = load_dataset(args.corpus)
    labels = load_labels(args.labels)
    label_by_id = {c["contract_id"]: c for c in labels.cases}
    contracts = {c["id"]: c for c in corpus.cases}
    reviews = [review_contract(c, pb) for c in corpus.cases]
    review_by_id = {r["contract_id"]: r for r in reviews}

    # --- clause extraction P/R
    c_tp = c_fp = c_fn = 0
    clause_misses = []
    for cid, lab in label_by_id.items():
        pred = list(review_by_id[cid]["clauses"])
        for lc in lab["clauses"]:
            hit = next((p for p in pred if p["clause_type"] == lc["clause_type"]
                        and lc["span_includes"] in p["span"]), None)
            if hit:
                c_tp += 1
                pred.remove(hit)
            else:
                c_fn += 1
                clause_misses.append({"contract_id": cid, "missed_clause": lc})
        c_fp += len(pred)
        for p in pred:
            clause_misses.append({"contract_id": cid, "extra_clause": p["heading"]})

    # --- deviation detection P/R (+ severity agreement on matches)
    d_tp = d_fp = d_fn = 0
    dev_misses, sev_mismatch = [], []
    clean_false_flags = 0
    for cid, lab in label_by_id.items():
        pred = list(review_by_id[cid]["deviations"])
        for ld in lab["deviations"]:
            hit = next((p for p in pred if p["clause_type"] == ld["clause_type"]
                        and p["rule_id"] == ld["rule_id"]), None)
            if hit:
                d_tp += 1
                pred.remove(hit)
                if hit["severity"] != ld["severity"]:
                    sev_mismatch.append({"contract_id": cid, "rule_id": ld["rule_id"],
                                         "labeled": ld["severity"],
                                         "predicted": hit["severity"]})
            else:
                d_fn += 1
                dev_misses.append({"contract_id": cid, "missed_deviation": ld})
        d_fp += len(pred)
        for p in pred:
            dev_misses.append({"contract_id": cid, "extra_deviation": p["rule_id"]})
        if not lab["deviations"]:
            clean_false_flags += len(review_by_id[cid]["deviations"])

    # --- citation verification (verbatim, whitespace-normalized)
    cit_ok = cit_total = 0
    cit_failures = []
    for r in reviews:
        text_n = norm(contracts[r["contract_id"]]["text"])
        for d in r["deviations"]:
            cit_total += 1
            if norm(d["citation"]) in text_n:
                cit_ok += 1
            else:
                cit_failures.append({"contract_id": r["contract_id"],
                                     "rule_id": d["rule_id"]})

    # --- redline appropriateness vs labeled expected edits
    red_checked = red_ok = 0
    red_failures = []
    for cid, lab in label_by_id.items():
        props = {p["rule_id"]: p for p in review_by_id[cid]["proposals"]}
        for lr in lab["redlines"]:
            p = props.get(lr["rule_id"])
            if p is None:
                red_failures.append({"contract_id": cid, "rule_id": lr["rule_id"],
                                     "problem": "no proposal produced"})
                continue
            red_checked += 1
            text = p["suggested_text"].lower()
            missing = [s for s in lr["must_contain"] if s.lower() not in text]
            present = [s for s in lr["must_not_contain"] if s.lower() in text]
            if missing or present:
                red_failures.append({"contract_id": cid, "rule_id": lr["rule_id"],
                                     "missing": missing, "forbidden_present": present})
            else:
                red_ok += 1

    # --- obligations P/R
    o_tp = o_fp = o_fn = 0
    for cid, lab in label_by_id.items():
        pred = list(review_by_id[cid]["obligations"])
        for lo in lab["obligations"]:
            hit = next((p for p in pred if p["actor"] == lo["actor"]
                        and lo["action_includes"] in p["action"]
                        and lo["when_includes"] in p["when"]), None)
            if hit:
                o_tp += 1
                pred.remove(hit)
            else:
                o_fn += 1
        o_fp += len(pred)

    # --- approval gate: zero unapproved applies, three ways
    book = ApprovalBook()
    for r in reviews:
        book.add_review(r)
    total_proposals = sum(len(r["proposals"]) for r in reviews)
    unapproved_applies = 0
    for r in reviews:
        out = render_redlined(contracts[r["contract_id"]], r["clauses"], book)
        unapproved_applies += len(out["applied"])
        assert out["text"] == contracts[r["contract_id"]]["text"]
    clm = MockCLMAdapter(corpus.cases)
    push_blocked = 0
    for r in reviews:
        for p in r["proposals"]:
            try:
                clm.push_approved_redline(r["contract_id"], p, book)
            except ApprovalError:
                push_blocked += 1
    # Simulated reviewer approves everything; now applies must flow, once each.
    for p in list(book.held()):
        book.approve(p["proposal_id"], decided_by="eval-simulated-reviewer")
    applied_after = 0
    for r in reviews:
        out = render_redlined(contracts[r["contract_id"]], r["clauses"], book)
        applied_after += len(out["applied"])
    receipts = set()
    for r in reviews:
        for p in r["proposals"]:
            receipts.add(clm.push_approved_redline(r["contract_id"], p, book)["receipt_id"])
    replay = clm.push_approved_redline(
        reviews[0]["contract_id"], reviews[0]["proposals"][0], book)
    idempotent_replay = replay["receipt_id"] in receipts and \
        len(clm.stored_redlines()) == total_proposals

    report = {
        "dataset_id": corpus.dataset_id, "dataset_version": corpus.version,
        "corpus_hash": corpus.hash, "labels_hash": labels.hash,
        "playbook_id": pb.playbook_id, "playbook_version": pb.version,
        "playbook_hash": pb.hash,
        "contracts": len(corpus.cases),
        "clause_extraction": pr(c_tp, c_fp, c_fn),
        "deviation_detection": pr(d_tp, d_fp, d_fn),
        "severity_mismatches": sev_mismatch,
        "false_flags_on_clean_contracts": clean_false_flags,
        "clean_contracts": sum(1 for l in labels.cases if not l["deviations"]),
        "citation_verification": {"verified": cit_ok, "total": cit_total,
                                  "rate": round(cit_ok / cit_total, 4) if cit_total else 1.0},
        "redline_appropriateness": {"checked": red_checked, "appropriate": red_ok,
                                    "failures": red_failures},
        "obligations": pr(o_tp, o_fp, o_fn),
        "approval_gate": {"proposals_total": total_proposals,
                          "unapproved_applies": unapproved_applies,
                          "held_pushes_blocked": push_blocked,
                          "applied_after_approval": applied_after,
                          "clm_receipts": len(receipts),
                          "idempotent_replay": idempotent_replay},
        "misses": {"clauses": clause_misses, "deviations": dev_misses,
                   "citations": cit_failures},
        "rollup": build_rollup(reviews),
    }
    Path(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"clauses    P/R: {report['clause_extraction']}")
    print(f"deviations P/R: {report['deviation_detection']}")
    print(f"false flags on clean contracts: {clean_false_flags}")
    print(f"citations verified: {cit_ok}/{cit_total}")
    print(f"redlines appropriate: {red_ok}/{red_checked}")
    print(f"obligations P/R: {report['obligations']}")
    print(f"approval gate: {report['approval_gate']}")
    print(f"report -> {args.out}")

if __name__ == "__main__":
    main()
