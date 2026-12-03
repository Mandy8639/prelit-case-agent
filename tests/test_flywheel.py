import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from prelit.registry import load_dataset
from prelit.reviews import store_human_verdict, load_reviews, propose_eval_case, build_next_version

ROOT = Path(__file__).resolve().parents[1]

def test_review_and_version_bump(tmp_path):
    ds = load_dataset(ROOT / "data" / "dataset_v1.json")
    p = tmp_path / "reviews.jsonl"
    store_human_verdict(p, {"case_id": "PI-001", "dimension": "chronology_flags",
                            "verdict": "disagree", "note": "gap missed"})
    reviews = load_reviews(p)
    assert len(reviews) == 1
    case = ds.case("PI-001")
    new_case = propose_eval_case(case, {"dimension": "chronology_flags"})
    assert new_case["id"] == "PI-001-R1"
    v2 = build_next_version(ds, [new_case], "v2")
    assert v2.version == "v2" and len(v2.cases) == 61 and v2.hash != ds.hash
