"""SIMULATED provider portal — a small local web app shipped in this repo.

It is NOT a real law-firm CMS or insurer portal. It serves synthetic case
records from the frozen dataset so the Playwright browser agent can be
exercised end to end: login state, pagination, a mid-run portal failure
(first fetch of page >= 2 fails for 'flaky' cases; retry succeeds) and a
changed case fact (one case's insurer updates after the failed fetch).
"""
from __future__ import annotations
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

PAGE_SIZE = 4
_attempts: dict[str, int] = {}
_cases: dict[str, dict] = {}

def load_cases(dataset_path: str) -> None:
    raw = json.loads(Path(dataset_path).read_text(encoding="utf-8"))
    for c in raw["cases"]:
        if "portal" in c:  # dataset v3+ scenario cases carry no portal step
            _cases[c["portal"]["case_ref"]] = c

HTML = """<!DOCTYPE html><html><head><title>SIMULATED Provider Portal</title></head>
<body><h1>SIMULATED Provider Portal</h1><p>Synthetic data only. Not a real portal.</p>
<div id="login-box"><label>User <input id="user" value="operator"></label>
<label>Pass <input id="pass" type="password" value="demo"></label>
<button id="login-btn">Log in</button></div>
<div id="app" style="display:none">
<label>Case ref <input id="case-input"></label><button id="search-btn">Search</button>
<p>Insurer on file: <span id="case-insurer"></span></p>
<div id="error-banner" style="display:none">Portal error: temporary failure.
<button id="retry-btn">Retry</button></div>
<table><tbody id="rows"></tbody></table>
<p>Page <span id="page-num">1</span></p>
<button id="prev-page">Prev</button><button id="next-page">Next</button></div>
<script>
let page = 1, caseRef = '';
async function loadSummary(){
  const r = await fetch('/api/case?case=' + caseRef);
  const j = await r.json();
  document.getElementById('case-insurer').textContent = j.insurer;
}
async function loadPage(){
  const r = await fetch('/api/records?case=' + caseRef + '&page=' + page);
  if(!r.ok){ document.getElementById('error-banner').style.display='block'; return; }
  document.getElementById('error-banner').style.display='none';
  const j = await r.json();
  document.getElementById('page-num').textContent = page;
  const tb = document.getElementById('rows'); tb.innerHTML = '';
  j.records.forEach(rec => { const tr = document.createElement('tr');
    tr.className = 'record-row';
    tr.innerHTML = '<td>' + rec.provider + '</td><td>' + rec.doc_type + '</td><td>' + rec.date + '</td><td>' + rec.status + '</td>';
    tb.appendChild(tr); });
  document.getElementById('next-page').disabled = page >= j.total_pages;
}
document.getElementById('login-btn').onclick = async () => {
  const u = document.getElementById('user').value, p = document.getElementById('pass').value;
  const r = await fetch('/api/login', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({user:u, pass:p})});
  if(r.ok){ document.getElementById('login-box').style.display='none'; document.getElementById('app').style.display='block'; }
};
document.getElementById('search-btn').onclick = async () => { caseRef = document.getElementById('case-input').value; page = 1; await loadSummary(); await loadPage(); };
document.getElementById('next-page').onclick = async () => { page++; await loadPage(); };
document.getElementById('prev-page').onclick = async () => { if(page>1){ page--; await loadPage(); } };
document.getElementById('retry-btn').onclick = async () => { await loadPage(); await loadSummary(); };
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass
    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            body = HTML.encode()
            self.send_response(200); self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body); return
        q = parse_qs(u.query)
        ref = (q.get("case") or [""])[0]
        case = _cases.get(ref)
        if case is None:
            self._json(404, {"error": "unknown case"}); return
        if u.path == "/api/case":
            portal = case["portal"]
            insurer = case["expected"]["insurer"]
            if portal.get("updated_insurer") and _attempts.get(ref, 0) >= 2:
                insurer = portal["updated_insurer"]
            self._json(200, {"case_ref": ref, "insurer": insurer}); return
        if u.path == "/api/records":
            page = int((q.get("page") or ["1"])[0])
            _attempts[ref] = _attempts.get(ref, 0) + 1
            if case["portal"].get("flaky") and page >= 2 and _attempts[ref] <= 2:
                self._json(500, {"error": "simulated mid-run portal failure"}); return
            records = case["portal"]["records"]
            total_pages = max(1, (len(records) + PAGE_SIZE - 1) // PAGE_SIZE)
            chunk = records[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
            self._json(200, {"records": chunk, "total_pages": total_pages, "total": len(records)})
            return
        self._json(404, {"error": "not found"})
    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        if u.path == "/api/login":
            if payload.get("user") == "operator" and payload.get("pass") == "demo":
                self._json(200, {"ok": True}); return
            self._json(403, {"error": "bad credentials"}); return
        self._json(404, {"error": "not found"})

def serve(dataset_path: str, port: int = 0) -> ThreadingHTTPServer:
    load_cases(dataset_path)
    _attempts.clear()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return server

if __name__ == "__main__":
    import sys, threading
    srv = serve(sys.argv[1] if len(sys.argv) > 1 else "data/dataset_v1.json",
                int(sys.argv[2]) if len(sys.argv) > 2 else 8765)
    print(f"SIMULATED portal on http://127.0.0.1:{srv.server_address[1]}")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import time
    try:
        while True: time.sleep(1)
    except KeyboardInterrupt:
        pass
