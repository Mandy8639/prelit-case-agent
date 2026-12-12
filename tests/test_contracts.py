"""Tests for the contract-intelligence layer (all fixtures synthetic)."""
import json
from pathlib import Path
import pytest
from prelit.registry import load_dataset, content_hash
from prelit.contracts.playbook import load_playbook, PlaybookError
from prelit.contracts.segment import segment_contract, classify_clause
from prelit.contracts.review import review_contract, build_rollup, extract_obligations
from prelit.contracts.approval import ApprovalBook, ApprovalError, render_redlined
from prelit.contracts.clm import MockCLMAdapter

ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture(scope="module")
def pb():
    return load_playbook(ROOT / "data" / "playbook_v1.json")

@pytest.fixture(scope="module")
def corpus():
    return load_dataset(ROOT / "data" / "contracts_v1.json")

def test_playbook_hash_verifies(pb):
    assert pb.playbook_id == "synthetic-customer-playbook"
    assert len(pb.rules) == 12

def test_playbook_tamper_raises(tmp_path, pb):
    raw = json.loads((ROOT / "data" / "playbook_v1.json").read_text())
    raw["rules"][0]["severity"] = "low"
    p = tmp_path / "pb.json"
    p.write_text(json.dumps(raw))
    with pytest.raises(PlaybookError):
        load_playbook(p)

def test_classify_headings():
    assert classify_clause("Limitation of Liability") == "liability_cap"
    assert classify_clause("Liability") == "liability_cap"
    assert classify_clause("Confidentiality Obligations") == "confidentiality"
    assert classify_clause("Data Protection and Security") == "data_protection"
    assert classify_clause("Term") == "term_termination"
    assert classify_clause("Term and Termination") == "term_termination"
    assert classify_clause("Governing Law") == "governing_law"
    assert classify_clause("Fees and Payment") == "other"

def test_segmentation_counts(corpus):
    counts = {c["id"]: len(segment_contract(c["text"])) for c in corpus.cases}
    assert counts == {"CTR-MSA-01": 10, "CTR-MSA-02": 10, "CTR-NDA-01": 5,
                      "CTR-NDA-02": 5, "CTR-DPA-01": 5, "CTR-MSA-03": 10}

def test_review_clean_contracts_have_no_deviations(corpus, pb):
    for cid in ("CTR-NDA-02", "CTR-MSA-03"):
        r = review_contract(corpus.case(cid), pb)
        assert r["deviations"] == [], cid

def test_review_flags_planted_deviations(corpus, pb):
    r = review_contract(corpus.case("CTR-MSA-02"), pb)
    rules = {d["rule_id"] for d in r["deviations"]}
    assert rules == {"data_protection.breach_notice_72h",
                     "data_protection.subprocessor_notice",
                     "liability_cap.no_uncapped",
                     "indemnification.mutual_required"}

def test_every_citation_is_verbatim(corpus, pb):
    for c in corpus.cases:
        r = review_contract(c, pb)
        for d in r["deviations"]:
            assert d["citation"] in c["text"], (c["id"], d["rule_id"])

def test_subprocessor_notice_scoped_to_subprocessor_sentence(corpus, pb):
    # CTR-DPA-01 promises breach notification in the same clause; that must
    # not count as notice of sub-processor changes.
    r = review_contract(corpus.case("CTR-DPA-01"), pb)
    assert any(d["rule_id"] == "data_protection.subprocessor_notice"
               for d in r["deviations"])

def test_obligations_need_a_when():
    text = ("The Provider shall indemnify the Customer against all claims. "
            "The Provider shall pay all fees within thirty (30) days.")
    obs = extract_obligations(text)
    assert len(obs) == 1
    assert obs[0]["actor"] == "Provider"
    assert obs[0]["when"] == "within thirty (30) days"

def test_proposals_start_held_and_render_applies_nothing(corpus, pb):
    contract = corpus.case("CTR-MSA-01")
    r = review_contract(contract, pb)
    book = ApprovalBook()
    book.add_review(r)
    assert all(p["status"] == "HELD_FOR_APPROVAL" for p in r["proposals"])
    out = render_redlined(contract, r["clauses"], book)
    assert out["applied"] == []
    assert out["text"] == contract["text"]

def test_approval_then_render_applies_only_that_clause(corpus, pb):
    contract = corpus.case("CTR-MSA-01")
    r = review_contract(contract, pb)
    book = ApprovalBook()
    book.add_review(r)
    target = next(p for p in r["proposals"]
                  if p["rule_id"] == "governing_law.allowed_state")
    book.approve(target["proposal_id"], decided_by="test-reviewer")
    out = render_redlined(contract, r["clauses"], book)
    assert out["applied"] == [target["proposal_id"]]
    assert "State of Delaware" in out["text"]
    assert "State of Nevada" not in out["text"]
    assert "five hundred thousand dollars" in out["text"]  # unapproved: untouched

def test_double_decision_raises(corpus, pb):
    r = review_contract(corpus.case("CTR-NDA-01"), pb)
    book = ApprovalBook()
    book.add_review(r)
    pid = r["proposals"][0]["proposal_id"]
    book.reject(pid, decided_by="test-reviewer")
    with pytest.raises(ApprovalError):
        book.approve(pid, decided_by="test-reviewer")

def test_clm_push_requires_approval_and_is_idempotent(corpus, pb):
    contract = corpus.case("CTR-NDA-01")
    r = review_contract(contract, pb)
    book = ApprovalBook()
    book.add_review(r)
    clm = MockCLMAdapter(corpus.cases)
    proposal = r["proposals"][0]
    with pytest.raises(ApprovalError):
        clm.push_approved_redline(contract["id"], proposal, book)
    book.approve(proposal["proposal_id"], decided_by="test-reviewer")
    first = clm.push_approved_redline(contract["id"], proposal, book)
    second = clm.push_approved_redline(contract["id"], proposal, book)
    assert first == second
    assert len(clm.stored_redlines()) == 1

def test_rollup_totals(corpus, pb):
    reviews = [review_contract(c, pb) for c in corpus.cases]
    roll = build_rollup(reviews)
    assert roll["portfolio"]["contracts_reviewed"] == 6
    assert roll["portfolio"]["total_deviations"] == 10
    assert roll["portfolio"]["clean_contracts"] == 2
    assert roll["portfolio"]["total_obligations"] == 16

def test_corpus_and_labels_hashes_locked():
    corpus = json.loads((ROOT / "data" / "contracts_v1.json").read_text())
    labels = json.loads((ROOT / "data" / "contracts_labels_v1.json").read_text())
    assert content_hash(corpus["cases"]) == corpus["content_hash"]
    assert content_hash(labels["cases"]) == labels["content_hash"]
