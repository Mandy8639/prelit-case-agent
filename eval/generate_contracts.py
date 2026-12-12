"""Authoring script for the synthetic contract corpus, playbook, and labels.

Everything in this file is hand-authored synthetic content: invented company
names, invented contract language, and labels written by hand BEFORE any
extractor or checker code existed. The labels describe what a correct review
should find in each contract (planted deviations, expected clauses, expected
obligations, expected redline content). They are never derived from the
review engine's output.

Running this script writes three hash-locked files:
  data/playbook_v1.json          (the fictional customer's standard positions)
  data/contracts_v1.json         (the contract corpus)
  data/contracts_labels_v1.json  (the frozen labels)

Usage: python eval/generate_contracts.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from prelit.registry import content_hash

# ---------------------------------------------------------------------------
# Playbook: one fictional customer's standard positions, as data.
# Each rule carries the parameters its checker uses. Severity is the
# customer's own triage choice, recorded here rather than in code.
# ---------------------------------------------------------------------------
PLAYBOOK = {
    "playbook_id": "synthetic-customer-playbook",
    "version": "v1",
    "customer": "Fictional customer (synthetic)",
    "allowed_governing_law": ["Delaware", "New York", "California"],
    "standard_governing_law": "Delaware",
    "rules": [
        {"rule_id": "confidentiality.no_perpetual", "clause_type": "confidentiality",
         "severity": "high", "kind": "forbidden", "pattern": "perpetu",
         "description": "Confidentiality obligations must not be perpetual or indefinite."},
        {"rule_id": "confidentiality.term_max_5y", "clause_type": "confidentiality",
         "severity": "medium", "kind": "numeric", "max_years": 5,
         "description": "Confidentiality survival must be stated and must not exceed 5 years."},
        {"rule_id": "confidentiality.term_missing", "clause_type": "confidentiality",
         "severity": "low", "kind": "numeric",
         "description": "Confidentiality survival period is not stated."},
        {"rule_id": "liability_cap.no_uncapped", "clause_type": "liability_cap",
         "severity": "high", "kind": "forbidden", "pattern": "unlimited",
         "description": "Liability must not be stated as unlimited."},
        {"rule_id": "liability_cap.cap_basis_fees_12mo", "clause_type": "liability_cap",
         "severity": "medium", "kind": "required",
         "description": "The liability cap must be based on fees paid in the twelve (12) months preceding the claim."},
        {"rule_id": "liability_cap.cap_missing", "clause_type": "liability_cap",
         "severity": "high", "kind": "required",
         "description": "The contract states no liability cap at all."},
        {"rule_id": "indemnification.mutual_required", "clause_type": "indemnification",
         "severity": "medium", "kind": "required",
         "patterns": ["each party shall indemnify", "mutually"],
         "description": "Indemnification must be mutual (each party indemnifies the other)."},
        {"rule_id": "governing_law.allowed_state", "clause_type": "governing_law",
         "severity": "medium", "kind": "allowed_set",
         "description": "Governing law must be one of the approved states."},
        {"rule_id": "term_termination.notice_min_30", "clause_type": "term_termination",
         "severity": "medium", "kind": "numeric", "min_days": 30,
         "description": "Termination for convenience requires at least 30 days of prior written notice."},
        {"rule_id": "data_protection.breach_notice_72h", "clause_type": "data_protection",
         "severity": "high", "kind": "numeric", "max_hours": 72,
         "description": "Breach or security-incident notification must be within 72 hours of awareness."},
        {"rule_id": "data_protection.breach_notice_missing", "clause_type": "data_protection",
         "severity": "high", "kind": "required",
         "description": "The data protection clause states no breach notification period."},
        {"rule_id": "data_protection.subprocessor_notice", "clause_type": "data_protection",
         "severity": "medium", "kind": "required",
         "patterns": ["prior written notice", "prior written consent", "notify", "notice of"],
         "description": "Sub-processor changes require prior written notice to, or consent of, the customer."},
    ],
    "standard_language": {
        "confidentiality": (
            "Each party shall hold the other party's Confidential Information in confidence "
            "for a period of three (3) years following the date of disclosure and shall not "
            "disclose it except as permitted under this Agreement."
        ),
        "liability_cap": (
            "Each party's aggregate liability arising under or in connection with this "
            "Agreement shall not exceed the fees paid under this Agreement in the twelve "
            "(12) months immediately preceding the event giving rise to the claim."
        ),
        "indemnification": (
            "Each party shall indemnify, defend, and hold harmless the other party from and "
            "against third-party claims arising from the indemnifying party's breach of this "
            "Agreement or its negligence or willful misconduct."
        ),
        "governing_law": (
            "This Agreement shall be governed by and construed in accordance with the laws "
            "of the State of Delaware, without regard to its conflict-of-law principles."
        ),
        "term_termination": (
            "Either party may terminate this Agreement for convenience upon thirty (30) "
            "days' prior written notice to the other party."
        ),
        "data_protection": (
            "The Provider shall notify the Customer of any confirmed personal data breach "
            "within seventy-two (72) hours of becoming aware of it. The Provider shall "
            "provide prior written notice before appointing any new sub-processors that "
            "will process Customer Data."
        ),
    },
}

# ---------------------------------------------------------------------------
# Contract corpus. All parties are invented. Durations are written in the
# "word (digit)" style throughout so the texts read like real contracts.
# ---------------------------------------------------------------------------
CONTRACTS = [
    {
        "id": "CTR-MSA-01", "kind": "MSA",
        "title": "Master Services Agreement",
        "parties": {"provider": "Aurora Analytics, Inc.", "customer": "Bluepeak Retail Group, Inc."},
        "effective_date": "2026-01-15",
        "text": """MASTER SERVICES AGREEMENT

This Master Services Agreement (the "Agreement") is entered into between Aurora Analytics, Inc. ("Provider") and Bluepeak Retail Group, Inc. ("Customer"), effective January 15, 2026.

1. Services. The Provider shall provide the hosted analytics platform and related support services described in each Order Form (the "Services"). The Provider shall host quarterly service reviews upon reasonable request by the Customer.

2. Fees and Payment. The Customer shall pay all undisputed invoices within thirty (30) days of the invoice date. Late amounts accrue interest at one percent (1.0%) per month until paid.

3. Confidentiality. Each party agrees to hold the other party's Confidential Information in confidence for a period of three (3) years following the date of disclosure. Neither party shall use the other party's Confidential Information except as necessary to perform under this Agreement.

4. Data Protection and Security. The Provider shall notify the Customer of any confirmed personal data breach without undue delay and in any event within seventy-two (72) hours of becoming aware of it. The Provider shall provide at least thirty (30) days' prior written notice before appointing any new sub-processor that will process Customer Data.

5. Limitation of Liability. Except for amounts payable under Section 6, each party's aggregate liability arising under or in connection with this Agreement shall not exceed five hundred thousand dollars ($500,000).

6. Indemnification. Each party shall indemnify, defend, and hold harmless the other party from and against third-party claims arising from the indemnifying party's gross negligence or willful misconduct.

7. Intellectual Property. Each party retains all right, title, and interest in and to its intellectual property. The Provider grants the Customer a non-exclusive license to use the Services during the Term.

8. Term and Termination. This Agreement begins on the Effective Date and continues for an initial term of one (1) year. Either party may terminate this Agreement for convenience upon fifteen (15) days' prior written notice to the other party. Upon termination, the Provider shall return or destroy all Customer Data within thirty (30) days.

9. Governing Law. This Agreement shall be governed by and construed in accordance with the laws of the State of Nevada, without regard to its conflict-of-law principles.

10. Notices. All notices under this Agreement must be in writing and are deemed given when delivered by email with confirmation of receipt to the addresses set out in the applicable Order Form.""",
    },
    {
        "id": "CTR-MSA-02", "kind": "MSA",
        "title": "Master Services Agreement",
        "parties": {"provider": "Aurora Analytics, Inc.", "customer": "Northwind Logistics, Inc."},
        "effective_date": "2026-02-01",
        "text": """MASTER SERVICES AGREEMENT

This Master Services Agreement (the "Agreement") is entered into between Aurora Analytics, Inc. ("Provider") and Northwind Logistics, Inc. ("Customer"), effective February 1, 2026.

1. Services. The Provider shall provide the route-planning platform and related support services described in each Order Form (the "Services"). The Customer shall designate a single point of contact for this Agreement within fifteen (15) days of the Effective Date.

2. Fees and Payment. The Customer shall pay all undisputed invoices within forty-five (45) days of the invoice date.

3. Confidentiality. Each party agrees to hold the other party's Confidential Information in confidence for a period of five (5) years following the date of disclosure. Neither party shall disclose the other party's Confidential Information except to its representatives with a need to know.

4. Data Protection and Security. The Provider shall notify the Customer of any confirmed security incident within thirty (30) days of discovery. The Provider engages third-party hosting providers to support the Services.

5. Limitation of Liability. The Provider's aggregate liability under this Agreement shall be unlimited, and no cap or limitation of any kind shall apply to amounts arising under this Section.

6. Indemnification. The Customer shall indemnify, defend, and hold harmless the Provider and its affiliates from and against any and all claims, damages, and expenses without limitation.

7. Intellectual Property. Each party retains all right, title, and interest in and to its intellectual property. The Provider grants the Customer a non-exclusive license to use the Services during the Term.

8. Term and Termination. This Agreement begins on the Effective Date and continues for an initial term of two (2) years. Either party may terminate this Agreement for convenience upon thirty (30) days' prior written notice to the other party. Upon expiration or termination, the Customer shall cease all use of the Services within ten (10) days.

9. Governing Law. This Agreement shall be governed by and construed in accordance with the laws of the State of Delaware, without regard to its conflict-of-law principles.

10. Assignment. Neither party may assign this Agreement without the other party's prior written consent, except to a successor in connection with a sale of all or substantially all of its business.""",
    },
    {
        "id": "CTR-NDA-01", "kind": "NDA",
        "title": "Mutual Non-Disclosure Agreement",
        "parties": {"disclosing_party": "Cedarpoint Health, Inc.", "receiving_party": "Aurora Analytics, Inc."},
        "effective_date": "2026-03-10",
        "text": """MUTUAL NON-DISCLOSURE AGREEMENT

This Mutual Non-Disclosure Agreement (the "Agreement") is entered into between Cedarpoint Health, Inc. ("Disclosing Party") and Aurora Analytics, Inc. ("Receiving Party"), effective March 10, 2026, in connection with a possible business relationship (the "Purpose").

1. Definitions. "Confidential Information" means all non-public information disclosed by the Disclosing Party to the Receiving Party, whether orally, in writing, or by inspection, that is marked confidential or that reasonably should be understood to be confidential.

2. Confidentiality Obligations. The Receiving Party shall hold all Confidential Information in strict confidence in perpetuity, and shall not disclose it to any third party except as permitted under this Agreement. The Receiving Party shall limit disclosure of Confidential Information to those representatives who need to know it for the Purpose.

3. Term. This Agreement takes effect on the Effective Date and remains in force for two (2) years. Upon termination of this Agreement, the Receiving Party shall return or destroy all Confidential Information within fifteen (15) days of termination.

4. Governing Law. This Agreement shall be governed by and construed in accordance with the laws of the State of New York, without regard to its conflict-of-law principles.

5. General. This Agreement is the entire agreement between the parties regarding the subject matter here and supersedes all prior discussions. This Agreement may be signed in counterparts.""",
    },
    {
        "id": "CTR-NDA-02", "kind": "NDA",
        "title": "Mutual Non-Disclosure Agreement",
        "parties": {"disclosing_party": "Harbor Lane Foods, LLC", "receiving_party": "Kestrel Manufacturing, LLC"},
        "effective_date": "2026-03-22",
        "text": """MUTUAL NON-DISCLOSURE AGREEMENT

This Mutual Non-Disclosure Agreement (the "Agreement") is entered into between Harbor Lane Foods, LLC ("Disclosing Party") and Kestrel Manufacturing, LLC ("Receiving Party"), effective March 22, 2026, in connection with a possible supply relationship (the "Purpose").

1. Definitions. "Confidential Information" means all non-public information disclosed by the Disclosing Party to the Receiving Party, whether orally, in writing, or by inspection, that is marked confidential or that reasonably should be understood to be confidential.

2. Confidentiality Obligations. The Receiving Party shall hold all Confidential Information in confidence for a period of three (3) years following the date of disclosure. The Receiving Party shall return all Confidential Information to the Disclosing Party upon written request.

3. Term. This Agreement takes effect on the Effective Date and remains in force for two (2) years.

4. Governing Law. This Agreement shall be governed by and construed in accordance with the laws of the State of California, without regard to its conflict-of-law principles.

5. General. This Agreement is the entire agreement between the parties regarding the subject matter here and supersedes all prior discussions. This Agreement may be signed in counterparts.""",
    },
    {
        "id": "CTR-DPA-01", "kind": "DPA",
        "title": "Data Processing Addendum",
        "parties": {"controller": "Cedarpoint Health, Inc.", "processor": "Aurora Analytics, Inc."},
        "effective_date": "2026-04-01",
        "text": """DATA PROCESSING ADDENDUM

This Data Processing Addendum (the "Addendum") is entered into between Cedarpoint Health, Inc. ("Controller") and Aurora Analytics, Inc. ("Processor"), effective April 1, 2026, and forms part of the services agreement between the parties.

1. Scope and Roles. The Controller determines the purposes and means of the processing of Personal Data. The Processor processes Personal Data only on documented instructions from the Controller.

2. Confidentiality. The Processor shall keep all Personal Data confidential for a period of five (5) years following its disclosure. The Processor shall ensure that persons authorized to process Personal Data are bound by confidentiality obligations.

3. Data Protection and Security. The Processor shall notify the Controller of a Personal Data Breach without undue delay and in any event within ten (10) days of becoming aware of it. The Processor may engage sub-processors at its sole discretion to support the Services. The Processor shall delete or return all Personal Data within sixty (60) days after the end of the Services.

4. Liability. The Processor's aggregate liability under this Addendum shall not exceed the fees paid under the Agreement in the twelve (12) months preceding the claim.

5. Governing Law. This Addendum shall be governed by and construed in accordance with the laws of the State of Delaware, without regard to its conflict-of-law principles.""",
    },
    {
        "id": "CTR-MSA-03", "kind": "MSA",
        "title": "Master Services Agreement",
        "parties": {"provider": "Aurora Analytics, Inc.", "customer": "Summit Trail Outfitters, Inc."},
        "effective_date": "2026-05-20",
        "text": """MASTER SERVICES AGREEMENT

This Master Services Agreement (the "Agreement") is entered into between Aurora Analytics, Inc. ("Provider") and Summit Trail Outfitters, Inc. ("Customer"), effective May 20, 2026.

1. Services. The Provider shall provide the inventory analytics platform and related support services described in each Order Form (the "Services"). The Provider shall host quarterly service reviews upon reasonable request by the Customer.

2. Fees and Payment. The Customer shall pay all undisputed invoices within thirty (30) days of the invoice date.

3. Confidentiality. Each party agrees to hold the other party's Confidential Information in confidence for a period of three (3) years following the date of disclosure. Neither party shall use the other party's Confidential Information except as necessary to perform under this Agreement.

4. Data Protection and Security. The Provider shall notify the Customer of any confirmed personal data breach without undue delay and in any event within seventy-two (72) hours of becoming aware of it. The Provider shall give at least thirty (30) days' prior written notice before appointing any new sub-processor that will process Customer Data.

5. Limitation of Liability. Each party's aggregate liability arising under or in connection with this Agreement shall not exceed the fees paid by the Customer under this Agreement during the twelve (12) months immediately preceding the claim.

6. Indemnification. Each party shall indemnify, defend, and hold harmless the other party from and against third-party claims arising from the indemnifying party's gross negligence or willful misconduct.

7. Intellectual Property. Each party retains all right, title, and interest in and to its intellectual property. The Provider grants the Customer a non-exclusive license to use the Services during the Term.

8. Term and Termination. This Agreement begins on the Effective Date and continues for an initial term of one (1) year. Either party may terminate this Agreement for convenience upon thirty (30) days' prior written notice to the other party. Upon termination, the Provider shall return or destroy all Customer Data within thirty (30) days.

9. Governing Law. This Agreement shall be governed by and construed in accordance with the laws of the State of New York, without regard to its conflict-of-law principles.

10. Notices. All notices under this Agreement must be in writing and are deemed given when delivered by email with confirmation of receipt to the addresses set out in the applicable Order Form.""",
    },
]

# ---------------------------------------------------------------------------
# Frozen labels. Written by hand from the texts above, before any checker
# code existed. span_includes / citation_includes are verbatim substrings of
# the contract text, so a label can always be traced back to source text.
# ---------------------------------------------------------------------------
def _cl(clause_type, heading, span_includes):
    return {"clause_type": clause_type, "heading": heading, "span_includes": span_includes}

def _dev(clause_type, rule_id, severity, citation_includes):
    return {"clause_type": clause_type, "rule_id": rule_id, "severity": severity,
            "citation_includes": citation_includes}

def _red(rule_id, clause_type, must_contain, must_not_contain):
    return {"rule_id": rule_id, "clause_type": clause_type,
            "must_contain": must_contain, "must_not_contain": must_not_contain}

def _ob(actor, action_includes, when_includes):
    return {"actor": actor, "action_includes": action_includes, "when_includes": when_includes}

LABELS = [
    {
        "contract_id": "CTR-MSA-01",
        "clauses": [
            _cl("other", "Services", "hosted analytics platform"),
            _cl("other", "Fees and Payment", "undisputed invoices"),
            _cl("confidentiality", "Confidentiality", "for a period of three (3) years"),
            _cl("data_protection", "Data Protection and Security", "seventy-two (72) hours"),
            _cl("liability_cap", "Limitation of Liability", "five hundred thousand dollars"),
            _cl("indemnification", "Indemnification", "Each party shall indemnify"),
            _cl("ip_ownership", "Intellectual Property", "retains all right, title, and interest"),
            _cl("term_termination", "Term and Termination", "fifteen (15) days"),
            _cl("governing_law", "Governing Law", "State of Nevada"),
            _cl("other", "Notices", "deemed given when delivered by email"),
        ],
        "deviations": [
            _dev("liability_cap", "liability_cap.cap_basis_fees_12mo", "medium",
                 "shall not exceed five hundred thousand dollars"),
            _dev("governing_law", "governing_law.allowed_state", "medium", "State of Nevada"),
            _dev("term_termination", "term_termination.notice_min_30", "medium",
                 "fifteen (15) days' prior written notice"),
        ],
        "redlines": [
            _red("liability_cap.cap_basis_fees_12mo", "liability_cap",
                 ["shall not exceed", "twelve (12) months"], ["five hundred thousand"]),
            _red("governing_law.allowed_state", "governing_law",
                 ["State of Delaware"], ["Nevada"]),
            _red("term_termination.notice_min_30", "term_termination",
                 ["thirty (30) days"], ["fifteen"]),
        ],
        "obligations": [
            _ob("Provider", "host quarterly service reviews", "upon reasonable request"),
            _ob("Customer", "pay all undisputed invoices", "within thirty (30) days"),
            _ob("Provider", "notify the Customer of any confirmed personal data breach",
                "within seventy-two (72) hours"),
            _ob("Provider", "return or destroy all Customer Data", "within thirty (30) days"),
        ],
    },
    {
        "contract_id": "CTR-MSA-02",
        "clauses": [
            _cl("other", "Services", "route-planning platform"),
            _cl("other", "Fees and Payment", "forty-five (45) days"),
            _cl("confidentiality", "Confidentiality", "for a period of five (5) years"),
            _cl("data_protection", "Data Protection and Security", "confirmed security incident"),
            _cl("liability_cap", "Limitation of Liability", "shall be unlimited"),
            _cl("indemnification", "Indemnification", "The Customer shall indemnify"),
            _cl("ip_ownership", "Intellectual Property", "retains all right, title, and interest"),
            _cl("term_termination", "Term and Termination", "thirty (30) days' prior written notice"),
            _cl("governing_law", "Governing Law", "State of Delaware"),
            _cl("other", "Assignment", "may assign this Agreement"),
        ],
        "deviations": [
            _dev("data_protection", "data_protection.breach_notice_72h", "high",
                 "within thirty (30) days of discovery"),
            _dev("data_protection", "data_protection.subprocessor_notice", "medium",
                 "Data Protection and Security"),
            _dev("liability_cap", "liability_cap.no_uncapped", "high", "shall be unlimited"),
            _dev("indemnification", "indemnification.mutual_required", "medium",
                 "without limitation"),
        ],
        "redlines": [
            _red("data_protection.breach_notice_72h", "data_protection",
                 ["seventy-two (72) hours"], ["thirty (30) days"]),
            _red("data_protection.subprocessor_notice", "data_protection",
                 ["sub-processors", "prior written notice"], []),
            _red("liability_cap.no_uncapped", "liability_cap",
                 ["shall not exceed", "twelve (12) months"], ["unlimited"]),
            _red("indemnification.mutual_required", "indemnification",
                 ["Each party shall indemnify"], ["without limitation"]),
        ],
        "obligations": [
            _ob("Customer", "designate a single point of contact", "within fifteen (15) days"),
            _ob("Customer", "pay all undisputed invoices", "within forty-five (45) days"),
            _ob("Provider", "notify the Customer of any confirmed security incident",
                "within thirty (30) days"),
            _ob("Customer", "cease all use of the Services", "within ten (10) days"),
        ],
    },
    {
        "contract_id": "CTR-NDA-01",
        "clauses": [
            _cl("other", "Definitions", "means all non-public information"),
            _cl("confidentiality", "Confidentiality Obligations", "in perpetuity"),
            _cl("term_termination", "Term", "remains in force for two (2) years"),
            _cl("governing_law", "Governing Law", "State of New York"),
            _cl("other", "General", "entire agreement between the parties"),
        ],
        "deviations": [
            _dev("confidentiality", "confidentiality.no_perpetual", "high", "in perpetuity"),
        ],
        "redlines": [
            _red("confidentiality.no_perpetual", "confidentiality",
                 ["three (3) years"], ["perpetu"]),
        ],
        "obligations": [
            _ob("Receiving Party", "return or destroy all Confidential Information",
                "within fifteen (15) days"),
        ],
    },
    {
        "contract_id": "CTR-NDA-02",
        "clauses": [
            _cl("other", "Definitions", "means all non-public information"),
            _cl("confidentiality", "Confidentiality Obligations", "for a period of three (3) years"),
            _cl("term_termination", "Term", "remains in force for two (2) years"),
            _cl("governing_law", "Governing Law", "State of California"),
            _cl("other", "General", "entire agreement between the parties"),
        ],
        "deviations": [],
        "redlines": [],
        "obligations": [
            _ob("Receiving Party", "return all Confidential Information",
                "upon written request"),
        ],
    },
    {
        "contract_id": "CTR-DPA-01",
        "clauses": [
            _cl("other", "Scope and Roles", "determines the purposes and means"),
            _cl("confidentiality", "Confidentiality", "for a period of five (5) years"),
            _cl("data_protection", "Data Protection and Security", "Personal Data Breach"),
            _cl("liability_cap", "Liability", "shall not exceed the fees paid"),
            _cl("governing_law", "Governing Law", "State of Delaware"),
        ],
        "deviations": [
            _dev("data_protection", "data_protection.breach_notice_72h", "high",
                 "within ten (10) days of becoming aware of it"),
            _dev("data_protection", "data_protection.subprocessor_notice", "medium",
                 "at its sole discretion"),
        ],
        "redlines": [
            _red("data_protection.breach_notice_72h", "data_protection",
                 ["seventy-two (72) hours"], ["ten (10) days"]),
            _red("data_protection.subprocessor_notice", "data_protection",
                 ["sub-processors", "prior written notice"], ["sole discretion"]),
        ],
        "obligations": [
            _ob("Processor", "notify the Controller of a Personal Data Breach",
                "within ten (10) days"),
            _ob("Processor", "delete or return all Personal Data", "within sixty (60) days"),
        ],
    },
    {
        "contract_id": "CTR-MSA-03",
        "clauses": [
            _cl("other", "Services", "inventory analytics platform"),
            _cl("other", "Fees and Payment", "undisputed invoices"),
            _cl("confidentiality", "Confidentiality", "for a period of three (3) years"),
            _cl("data_protection", "Data Protection and Security", "seventy-two (72) hours"),
            _cl("liability_cap", "Limitation of Liability", "during the twelve (12) months"),
            _cl("indemnification", "Indemnification", "Each party shall indemnify"),
            _cl("ip_ownership", "Intellectual Property", "retains all right, title, and interest"),
            _cl("term_termination", "Term and Termination", "thirty (30) days' prior written notice"),
            _cl("governing_law", "Governing Law", "State of New York"),
            _cl("other", "Notices", "deemed given when delivered by email"),
        ],
        "deviations": [],
        "redlines": [],
        "obligations": [
            _ob("Provider", "host quarterly service reviews", "upon reasonable request"),
            _ob("Customer", "pay all undisputed invoices", "within thirty (30) days"),
            _ob("Provider", "notify the Customer of any confirmed personal data breach",
                "within seventy-two (72) hours"),
            _ob("Provider", "return or destroy all Customer Data", "within thirty (30) days"),
        ],
    },
]

def main() -> None:
    data = ROOT / "data"
    pb_payload = {k: PLAYBOOK[k] for k in ("rules", "standard_language",
                                           "allowed_governing_law", "standard_governing_law")}
    playbook = dict(PLAYBOOK)
    playbook["content_hash"] = content_hash([pb_payload])
    (data / "playbook_v1.json").write_text(json.dumps(playbook, indent=1), encoding="utf-8")

    corpus = {"dataset_id": "prelit-contracts-synthetic", "version": "v1", "synthetic": True,
              "reference_date": "2026-12-12",
              "description": "6 hand-authored synthetic contracts (2 MSA, 2 NDA, 1 DPA, 1 clean MSA) with invented parties; generated by eval/generate_contracts.py.",
              "cases": CONTRACTS, "content_hash": content_hash(CONTRACTS)}
    (data / "contracts_v1.json").write_text(json.dumps(corpus, indent=1), encoding="utf-8")

    labels = {"dataset_id": "prelit-contracts-labels", "version": "v1", "synthetic": True,
              "reference_date": "2026-12-12",
              "description": "Hand-written labels for the contract corpus: expected clauses, planted deviations, expected redline content, and obligations. Authored before the review engine; never derived from its output.",
              "cases": LABELS, "content_hash": content_hash(LABELS)}
    (data / "contracts_labels_v1.json").write_text(json.dumps(labels, indent=1), encoding="utf-8")

    print("playbook hash ", playbook["content_hash"])
    print("corpus hash   ", corpus["content_hash"], f"({len(CONTRACTS)} contracts)")
    print("labels hash   ", labels["content_hash"],
          f"({sum(len(l['deviations']) for l in LABELS)} planted deviations,",
          f"{sum(len(l['clauses']) for l in LABELS)} labeled clauses,",
          f"{sum(len(l['obligations']) for l in LABELS)} labeled obligations)")

if __name__ == "__main__":
    main()
