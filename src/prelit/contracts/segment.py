"""Clause segmentation and classification for synthetic contracts.

Contracts in the corpus use numbered section headings on the same line as
the clause body ("3. Confidentiality. Each party agrees ..."). Segmentation
splits on those headings; classification reads the heading first (the
heading is the drafter's own label) and falls back to "other".
"""
from __future__ import annotations
import re

HEADING_RE = re.compile(r"(?m)^(\d+)\.\s+([A-Z][A-Za-z ,/&()\-]+?)\.\s+")

def classify_clause(heading: str) -> str:
    h = heading.strip().lower()
    if "liability" in h:
        return "liability_cap"
    if "indemnif" in h:
        return "indemnification"
    if "governing law" in h:
        return "governing_law"
    if "data protection" in h:
        return "data_protection"
    if "intellectual property" in h:
        return "ip_ownership"
    if "confidentiality" in h:
        return "confidentiality"
    if h == "term" or "termination" in h:
        return "term_termination"
    return "other"

def segment_contract(text: str) -> list[dict]:
    """Split contract text into clauses: [{index, heading, clause_type, span}]."""
    matches = list(HEADING_RE.finditer(text))
    clauses = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        span = text[m.start():end].strip()
        heading = m.group(2).strip()
        clauses.append({"index": int(m.group(1)), "heading": heading,
                        "clause_type": classify_clause(heading), "span": span})
    return clauses
