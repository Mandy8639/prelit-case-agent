"""Browser-agent tests: real Playwright against the locally served SIMULATED portal."""
import sys, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "portal"))
import pytest
import server as portal_server
from prelit.browser_agent import retrieve_records, retrieve_records_naive
from prelit.registry import load_dataset

ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture(scope="module")
def portal_url():
    srv = portal_server.serve(str(ROOT / "data" / "dataset_v1.json"), 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()

@pytest.fixture(scope="module")
def ds():
    return load_dataset(ROOT / "data" / "dataset_v1.json")

def test_login_pagination_and_recovery(portal_url, ds):
    case = ds.case("EDGE-03")  # flaky, multi-page
    result = retrieve_records(portal_url, "EDGE-03")
    assert result["records_found"] == case["expected"]["portal_record_count"]
    assert result["recovered_from_failure"] is True

def test_naive_baseline_fails_flaky_case(portal_url, ds):
    case = ds.case("EDGE-03")
    result = retrieve_records_naive(portal_url, "EDGE-03")
    assert result["records_found"] < case["expected"]["portal_record_count"]

def test_changed_fact_observed_after_retry(portal_url, ds):
    result = retrieve_records(portal_url, "EDGE-04")
    assert result["changed_fact_observed"] is True
    assert result["insurer_after"] == "Harbor Casualty"
