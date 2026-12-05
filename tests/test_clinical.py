"""Clinical-abstraction mode: extraction discipline, support
verification, adjudication, abstention, fabricated-support catches, and
queue execution. All data synthetic; the panel is simulated (see
prelit.clinical.PANEL_NOTICE).
"""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from prelit.clinical import (abstract_case, abstract_primary, adjudicate_case,
                             score_cohort, verify_support)
from prelit.clinical_executor import ClinicalExecutor
from prelit.pipeline import Pipeline
from prelit.registry import load_dataset
from prelit.workqueue import JobQueue

ROOT = Path(__file__).resolve().parents[1]
DS = load_dataset(ROOT / "data" / "clinical_v1.json")


def gold(case_id):
    return DS.case(case_id)["expected"]["gold"]


def run_case(case_id):
    case = DS.case(case_id)
    return adjudicate_case(case, abstract_case(case))


def test_dataset_is_hash_locked():
    assert DS.dataset_id == "prelit-clinical" and DS.version == "v1"
    assert len(DS.cases) == 12 and len(DS.hash) == 64


def test_latest_wins_for_primary_abstractor():
    a = abstract_primary(DS.case("CLIN-002"))
    assert a["current_dmt"]["value"] == "Ocrevus"      # switched in 2025 note
    assert a["latest_edss"]["value"] == "4.0"          # 2025 exam, not 2023
    assert a["mri_new_t2_lesions_latest"]["value"] == 3


def test_every_supported_value_carries_a_verbatim_excerpt():
    for case in DS.cases:
        for side in abstract_case(case).values():
            for var, entry in side.items():
                if entry["status"] == "supported" and "excerpt" in entry:
                    doc = next(d for d in case["documents"]
                               if d["doc_id"] == entry["source_doc"])
                    assert entry["excerpt"] in doc["text"], (case["id"], var)


def test_declined_therapy_distractor_is_not_current_dmt():
    a = abstract_primary(DS.case("CLIN-005"))
    assert a["current_dmt"]["value"] == "Aubagio"  # "Discussed starting Kesimpta; declined"


def test_abstention_when_record_does_not_support_a_variable():
    res = run_case("CLIN-003")
    assert res["variables"]["mri_new_t2_lesions_latest"]["status"] == "unsupported"
    assert res["variables"]["last_relapse_date"]["status"] == "unsupported"
    res = run_case("CLIN-006")
    assert res["variables"]["diagnosis"]["status"] == "unsupported"
    res = run_case("CLIN-011")
    assert res["variables"]["current_dmt"]["status"] == "unsupported"
    assert res["variables"]["latest_edss"]["status"] == "unsupported"


def test_relapse_count_window_and_coverage_rule():
    res = run_case("CLIN-008")  # 4 episodes, 3 inside the 12-month window
    assert res["variables"]["relapse_count_12m"]["value"] == 3
    assert res["variables"]["last_relapse_date"]["value"] == "2026-04-22"
    # CLIN-004: primary notes predate the window -> the count cannot be
    # grounded, so the mode abstains instead of reporting a clean zero.
    res = run_case("CLIN-004")
    assert res["variables"]["relapse_count_12m"]["status"] == "unsupported"


def test_verify_support_rejects_fabricated_citation():
    case = DS.case("CLIN-004")
    fabricated = {"value": "6.0", "status": "supported",
                  "excerpt": "Outside summary: EDSS reported as 6.0 at last outside visit.",
                  "source_doc": "CLIN-004-S1"}
    ok, reason = verify_support("latest_edss", fabricated, case["documents"])
    assert not ok and "does not support" in reason
    invented = {"value": "3.5", "status": "supported",
                "excerpt": "EDSS: 9.5 on examination.", "source_doc": "CLIN-004-E1"}
    ok, _ = verify_support("latest_edss", invented, case["documents"])
    assert not ok  # excerpt not verbatim in the cited document


def test_adjudication_rejects_fabricated_summary_claims():
    for cid, var in (("CLIN-004", "latest_edss"), ("CLIN-005", "current_dmt"),
                     ("CLIN-010", "last_relapse_date"), ("CLIN-010", "relapse_count_12m")):
        res = run_case(cid)
        entries = [e for e in res["adjudication_log"] if e["variable"] == var]
        assert entries and entries[0]["rejected_unverified"], (cid, var)
        assert res["variables"][var]["value"] == gold(cid)[var]["value"]


def test_adjudication_recency_and_verified_summary_claim():
    res = run_case("CLIN-002")  # both grounded; later-dated source wins
    entry = next(e for e in res["adjudication_log"] if e["variable"] == "current_dmt")
    assert entry["resolution"] == "Ocrevus" and "later-dated" in entry["reason"]
    res = run_case("CLIN-007")  # DMT only in the summary, in primary phrasing
    assert res["variables"]["current_dmt"]["value"] == "Lemtrada"
    entry = next(e for e in res["adjudication_log"] if e["variable"] == "current_dmt")
    assert "verifies against the record" in entry["reason"]


def test_agreement_produces_an_empty_adjudication_log():
    res = run_case("CLIN-012")
    assert res["adjudication_log"] == []


def test_cohort_scoring_is_perfect_on_the_frozen_set():
    results = {c["id"]: run_case(c["id"]) for c in DS.cases}
    s = score_cohort(DS.cases, results)
    assert s["variables_correct"] == s["variables_checked"] == 72
    assert s["fabricated_fills"] == 0
    assert s["groundedness"] == 1.0
    assert s["fabrications_caught"] == s["fabrications_expected"] == 4
    assert not s["missed_disagreements"] and not s["missed_fabrications"]
    assert all(pv["accuracy"] == 1.0 for pv in s["per_variable"].values())


def _executor(td):
    pipe = Pipeline(str(Path(td) / "ck.db"), str(Path(td) / "traces.jsonl"))
    queue = JobQueue(str(Path(td) / "queue.db"))
    return ClinicalExecutor(queue, pipe), queue, pipe


def test_clinical_job_runs_through_the_queue():
    with tempfile.TemporaryDirectory() as td:
        ex, queue, pipe = _executor(td)
        run = ex.run_job(DS.case("CLIN-001"))
        assert run["state"] == "COMPLETED"
        assert queue.effect_count("CLIN-001") == 2  # abstract + adjudicate
        states = [t["to_state"] for t in queue.transitions("CLIN-001")]
        assert states == ["QUEUED", "ABSTRACT", "COMPLETED"]
        assert run["result"]["variables"]["latest_edss"]["value"] == "2.5"


def test_clinical_stage_retry_recovers():
    with tempfile.TemporaryDirectory() as td:
        ex, queue, pipe = _executor(td)
        ex.fault_plan[("CLIN-003", "abstract")] = 1
        run = ex.run_job(DS.case("CLIN-003"))
        assert run["state"] == "COMPLETED"
        assert queue.attempts("CLIN-003", "abstract") == 2
        errs = [t for t in pipe.traces if t.get("outcome") == "error"]
        assert len(errs) == 1 and errs[0]["stage"] == "abstract"


def test_clinical_rerun_adopts_recorded_effects():
    with tempfile.TemporaryDirectory() as td:
        ex, queue, pipe = _executor(td)
        case = DS.case("CLIN-005")
        first = ex.run_job(case)
        second = ex.run_job(case)
        assert first["state"] == second["state"] == "COMPLETED"
        assert queue.effect_count("CLIN-005") == 2  # no duplicate effects
        assert second["result"]["variables"]["current_dmt"]["value"] == "Aubagio"
