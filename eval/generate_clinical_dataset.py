"""Clinical-abstraction dataset v1: 12 synthetic longitudinal neurology
(MS clinic) patient records, hash-locked before any eval run.

Every record is invented: synthetic patients, synthetic sites, multi-visit
notes / exam notes / MRI reports / referral summaries spanning months to
years. Gold labels are the adjudicated values a correct abstraction must
produce, plus the disagreements a correct adjudication must log and the
fabricated summary claims it must reject. Publishing follows the
registry rule: this dataset is a new (dataset_id, version); its content
hash is computed by prelit.registry and verified on load.

Case map (what each case proves):
  CLIN-001 longitudinal, values change -> recency disagreements resolved
  CLIN-002 DMT switch + relapses across years
  CLIN-003 no MRI documents, no relapses -> abstentions
  CLIN-004 fabricated EDSS in the referral summary -> rejected
  CLIN-005 fabricated DMT in the summary (+ a declined-therapy distractor
           in the primary note) -> rejected
  CLIN-006 diagnosis never stated -> abstention
  CLIN-007 current DMT stated only in the referral summary, in primary
           phrasing -> B's claim verifies and wins
  CLIN-008 relapse counting across a 12-month window (3 of 4 in window)
  CLIN-009 MRI lesion count improves -> latest wins
  CLIN-010 fabricated relapse in the summary -> rejected for both
           last_relapse_date and relapse_count_12m
  CLIN-011 sparse single note -> abstention-heavy
  CLIN-012 single visit + accurate summary -> full agreement, empty log
"""
from __future__ import annotations
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from prelit.registry import content_hash

RRMS = "relapsing-remitting multiple sclerosis"


def clinic(doc_id, site, date_, lines):
    return {"doc_id": doc_id, "kind": "clinic_note", "site": site, "date": date_,
            "text": f"CLINIC NOTE - {site}\nDate of service: {date_}\n" + "\n".join(lines)}


def exam(doc_id, site, date_, edss):
    return {"doc_id": doc_id, "kind": "exam_note", "site": site, "date": date_,
            "text": f"EXAM NOTE - {site}\nDate of service: {date_}\n"
                    f"Neurological examination performed.\nEDSS: {edss}."}


def mri(doc_id, site, date_, lesions):
    return {"doc_id": doc_id, "kind": "mri_report", "site": site, "date": date_,
            "text": f"MRI REPORT - {site}\nDate of service: {date_}\n"
                    f"MRI brain: {lesions} new T2 lesions compared with prior study."}


def summary(doc_id, date_, lines):
    return {"doc_id": doc_id, "kind": "referral_summary", "site": "Outside Practice",
            "date": date_,
            "text": f"REFERRAL SUMMARY - Outside Practice\nDate of service: {date_}\n"
                    + "\n".join(lines)}


def sup(value):
    return {"value": value, "status": "supported"}


def unsup():
    return {"value": None, "status": "unsupported"}


def case(cid, ref, docs, gold, disagreements=(), fabricated=()):
    return {"id": cid, "specialty": "neurology",
            "patient_ref": f"SYN-{cid}", "reference_date": ref,
            "documents": docs,
            "expected": {"gold": gold, "disagreements": list(disagreements),
                         "fabricated_rejected": list(fabricated)}}


CASES = [
    case("CLIN-001", "2026-06-01", [
        clinic("CLIN-001-N1", "Harbor Neurology", "2024-03-12", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Tecfidera.",
            "Relapse episode beginning 2024-01-20 is documented in the prior record."]),
        exam("CLIN-001-E1", "Harbor Neurology", "2024-03-12", "2.0"),
        mri("CLIN-001-M1", "Metro Imaging", "2024-04-02", 2),
        clinic("CLIN-001-N2", "Harbor Neurology", "2025-09-15", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Tecfidera."]),
        exam("CLIN-001-E2", "Harbor Neurology", "2025-09-15", "2.5"),
        mri("CLIN-001-M2", "Metro Imaging", "2025-10-01", 0),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Tecfidera"),
        "latest_edss": sup("2.5"), "last_relapse_date": sup("2024-01-20"),
        "relapse_count_12m": sup(0), "mri_new_t2_lesions_latest": sup(0)},
        disagreements=["latest_edss", "mri_new_t2_lesions_latest"]),

    case("CLIN-002", "2026-06-01", [
        clinic("CLIN-002-N1", "Harbor Neurology", "2023-05-10", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Tecfidera.",
            "Relapse episode beginning 2023-04-02 is documented in the prior record."]),
        exam("CLIN-002-E1", "Harbor Neurology", "2023-05-10", "3.0"),
        clinic("CLIN-002-N2", "Harbor Neurology", "2024-08-19", [
            f"Assessment: {RRMS}.",
            "Relapse episode beginning 2024-07-30 is reported by the patient.",
            "Current disease-modifying therapy: Tecfidera."]),
        clinic("CLIN-002-N3", "Harbor Neurology", "2025-11-03", [
            f"Assessment: {RRMS}.",
            "Relapse episode beginning 2025-10-12 is documented at this visit.",
            "Current disease-modifying therapy: Ocrevus."]),
        exam("CLIN-002-E2", "Harbor Neurology", "2025-11-03", "4.0"),
        mri("CLIN-002-M1", "Metro Imaging", "2025-11-20", 3),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Ocrevus"),
        "latest_edss": sup("4.0"), "last_relapse_date": sup("2025-10-12"),
        "relapse_count_12m": sup(1), "mri_new_t2_lesions_latest": sup(3)},
        disagreements=["current_dmt", "latest_edss"]),

    case("CLIN-003", "2026-06-01", [
        clinic("CLIN-003-N1", "Bayview Neurology", "2025-02-14", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Aubagio."]),
        exam("CLIN-003-E1", "Bayview Neurology", "2025-02-14", "1.5"),
        clinic("CLIN-003-N2", "Bayview Neurology", "2026-01-22", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Aubagio.",
            "No new symptoms since the last visit."]),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Aubagio"),
        "latest_edss": sup("1.5"), "last_relapse_date": unsup(),
        "relapse_count_12m": sup(0), "mri_new_t2_lesions_latest": unsup()}),

    case("CLIN-004", "2026-06-01", [
        clinic("CLIN-004-N1", "Harbor Neurology", "2025-04-08", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Aubagio."]),
        exam("CLIN-004-E1", "Harbor Neurology", "2025-04-08", "3.5"),
        summary("CLIN-004-S1", "2026-05-01", [
            "Outside summary: EDSS reported as 6.0 at last outside visit."]),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Aubagio"),
        "latest_edss": sup("3.5"), "last_relapse_date": unsup(),
        "relapse_count_12m": unsup(), "mri_new_t2_lesions_latest": unsup()},
        disagreements=["latest_edss"], fabricated=["latest_edss"]),

    case("CLIN-005", "2026-06-01", [
        clinic("CLIN-005-N1", "Harbor Neurology", "2025-06-16", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Aubagio.",
            "Discussed starting Kesimpta; patient declined."]),
        exam("CLIN-005-E1", "Harbor Neurology", "2025-06-16", "3.0"),
        summary("CLIN-005-S1", "2026-05-02", [
            "Outside summary: patient is reportedly receiving Kesimpta for MS."]),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Aubagio"),
        "latest_edss": sup("3.0"), "last_relapse_date": unsup(),
        "relapse_count_12m": sup(0), "mri_new_t2_lesions_latest": unsup()},
        disagreements=["current_dmt"], fabricated=["current_dmt"]),

    case("CLIN-006", "2025-06-01", [
        clinic("CLIN-006-N1", "Bayview Neurology", "2025-03-03", [
            "Patient seen for follow-up of demyelinating disease.",
            "Current disease-modifying therapy: Tecfidera.",
            "Relapse episode beginning 2025-02-10 is documented at this visit."]),
        exam("CLIN-006-E1", "Bayview Neurology", "2025-03-03", "2.0"),
        mri("CLIN-006-M1", "Metro Imaging", "2025-03-20", 1),
    ], {"diagnosis": unsup(), "current_dmt": sup("Tecfidera"),
        "latest_edss": sup("2.0"), "last_relapse_date": sup("2025-02-10"),
        "relapse_count_12m": sup(1), "mri_new_t2_lesions_latest": sup(1)}),

    case("CLIN-007", "2026-06-01", [
        clinic("CLIN-007-N1", "Harbor Neurology", "2025-08-11", [
            f"Assessment: {RRMS}.",
            "Therapy history is summarized in the referral packet."]),
        exam("CLIN-007-E1", "Harbor Neurology", "2025-08-11", "2.5"),
        summary("CLIN-007-S1", "2025-08-20", [
            "Current disease-modifying therapy: Lemtrada."]),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Lemtrada"),
        "latest_edss": sup("2.5"), "last_relapse_date": unsup(),
        "relapse_count_12m": sup(0), "mri_new_t2_lesions_latest": unsup()},
        disagreements=["current_dmt"]),

    case("CLIN-008", "2026-06-01", [
        clinic("CLIN-008-N1", "Harbor Neurology", "2023-01-16", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Tecfidera.",
            "Relapse episode beginning 2022-12-05 is documented in the prior record."]),
        clinic("CLIN-008-N2", "Harbor Neurology", "2025-07-07", [
            "Relapse episode beginning 2025-06-20 is documented at this visit.",
            "Current disease-modifying therapy: Tecfidera."]),
        clinic("CLIN-008-N3", "Harbor Neurology", "2025-12-01", [
            "Relapse episode beginning 2025-11-18 is documented at this visit."]),
        clinic("CLIN-008-N4", "Harbor Neurology", "2026-05-04", [
            f"Assessment: {RRMS}.",
            "Relapse episode beginning 2026-04-22 is documented at this visit.",
            "Current disease-modifying therapy: Ocrevus."]),
        exam("CLIN-008-E1", "Harbor Neurology", "2026-05-04", "4.5"),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Ocrevus"),
        "latest_edss": sup("4.5"), "last_relapse_date": sup("2026-04-22"),
        "relapse_count_12m": sup(3), "mri_new_t2_lesions_latest": unsup()},
        disagreements=["current_dmt"]),

    case("CLIN-009", "2026-06-01", [
        clinic("CLIN-009-N1", "Bayview Neurology", "2024-02-05", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Aubagio."]),
        exam("CLIN-009-E1", "Bayview Neurology", "2024-02-05", "3.0"),
        mri("CLIN-009-M1", "Metro Imaging", "2024-02-20", 4),
        clinic("CLIN-009-N2", "Bayview Neurology", "2026-02-10", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Aubagio."]),
        mri("CLIN-009-M2", "Metro Imaging", "2026-02-17", 0),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Aubagio"),
        "latest_edss": sup("3.0"), "last_relapse_date": unsup(),
        "relapse_count_12m": sup(0), "mri_new_t2_lesions_latest": sup(0)},
        disagreements=["mri_new_t2_lesions_latest"]),

    case("CLIN-010", "2026-06-01", [
        clinic("CLIN-010-N1", "Harbor Neurology", "2025-09-09", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Tecfidera.",
            "Relapse episode beginning 2025-08-15 is documented at this visit."]),
        exam("CLIN-010-E1", "Harbor Neurology", "2025-09-09", "2.0"),
        summary("CLIN-010-S1", "2026-05-03", [
            "Outside summary: a relapse reported on 2026-03-14 is mentioned."]),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Tecfidera"),
        "latest_edss": sup("2.0"), "last_relapse_date": sup("2025-08-15"),
        "relapse_count_12m": sup(1), "mri_new_t2_lesions_latest": unsup()},
        disagreements=["last_relapse_date", "relapse_count_12m"],
        fabricated=["last_relapse_date", "relapse_count_12m"]),

    case("CLIN-011", "2026-06-01", [
        clinic("CLIN-011-N1", "Bayview Neurology", "2026-03-02", [
            f"Assessment: {RRMS}.",
            "Brief initial visit; records requested from the prior practice."]),
    ], {"diagnosis": sup(RRMS), "current_dmt": unsup(),
        "latest_edss": unsup(), "last_relapse_date": unsup(),
        "relapse_count_12m": sup(0), "mri_new_t2_lesions_latest": unsup()}),

    case("CLIN-012", "2025-06-01", [
        clinic("CLIN-012-N1", "Harbor Neurology", "2025-04-14", [
            f"Assessment: {RRMS}.",
            "Current disease-modifying therapy: Tecfidera.",
            "Relapse episode beginning 2025-03-30 is documented at this visit."]),
        exam("CLIN-012-E1", "Harbor Neurology", "2025-04-14", "2.0"),
        mri("CLIN-012-M1", "Metro Imaging", "2025-04-21", 1),
        summary("CLIN-012-S1", "2025-05-01", [
            f"Outside summary: diagnosis listed as {RRMS}.",
            "Outside summary: patient is reportedly receiving Tecfidera for MS.",
            "Outside summary: EDSS reported as 2.0 at last outside visit."]),
    ], {"diagnosis": sup(RRMS), "current_dmt": sup("Tecfidera"),
        "latest_edss": sup("2.0"), "last_relapse_date": sup("2025-03-30"),
        "relapse_count_12m": sup(1), "mri_new_t2_lesions_latest": sup(1)}),
]


def main() -> None:
    out = {"dataset_id": "prelit-clinical", "version": "v1", "synthetic": True,
           "reference_date": "2026-06-01",
           "description": ("12 synthetic longitudinal neurology (MS clinic) patient "
                           "records for the clinical-abstraction mode: two simulated "
                           "abstractors, adjudicated gold, abstention and "
                           "fabricated-support cases. All records invented; the "
                           "panel is simulated (see prelit.clinical.PANEL_NOTICE)."),
           "cases": CASES}
    out["content_hash"] = content_hash(CASES)
    p = ROOT / "data" / "clinical_v1.json"
    p.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote {p}: {len(CASES)} cases, sha256 {out['content_hash']}")


if __name__ == "__main__":
    main()
