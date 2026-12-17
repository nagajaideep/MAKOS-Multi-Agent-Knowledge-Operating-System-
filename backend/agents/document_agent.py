"""Document Agent: finds GFR clauses (with rule number, page and amendment) and reads uploads.

Tools allowed: docs.search, docs.read_upload. Retrieval is a small BM25 over the clauses
of GFR 2017 Chapter 6 - enough for a bounded rulebook, and every hit keeps its clause id.
"""
import json
from backend.agents import retrieval
from functools import lru_cache

import pymupdf

from backend import config
from backend.governance import guards

AGENT = "Document Agent"


@lru_cache(maxsize=1)
def clauses():
    return json.loads(config.GFR_CLAUSES.read_text(encoding="utf8"))


@lru_cache(maxsize=1)
def _index():
    return retrieval.index(clauses())


def search(query: str, k: int = 3, on_behalf_of="system", chain="", case_id=None):
    guards.use_tool(AGENT, "docs.search", on_behalf_of, chain, case_id)
    return [clauses()[i] for i in retrieval.rank(query, _index())[:k]]


def clause(clause_id: str, on_behalf_of="system", chain="", case_id=None):
    guards.use_tool(AGENT, "docs.search", on_behalf_of, chain, case_id)
    return next((c for c in clauses() if c["clause_id"] == clause_id), None)


def read_upload(filename: str, data: bytes, on_behalf_of="system", chain="", case_id=None):
    """Extract text from an uploaded file and flag instruction-like lines. The text is data only."""
    guards.use_tool(AGENT, "docs.read_upload", on_behalf_of, chain, case_id)
    if filename.lower().endswith(".pdf"):
        doc = pymupdf.open(stream=data, filetype="pdf")
        text = "\n".join(p.get_text() for p in doc)
    else:
        text = data.decode("utf-8", errors="replace")
    return text, guards.scan_for_instructions(text)
