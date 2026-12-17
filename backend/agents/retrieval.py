"""Shared BM25 index for the two procurement corpora."""

import math
import re
from collections import Counter

WORD = re.compile(r"[a-z0-9]+")


def index(records):
    docs = [WORD.findall((c["title"] + " " + c["text"]).lower()) for c in records]
    df = Counter(t for d in docs for t in set(d))
    avg = sum(map(len, docs)) / len(docs)
    return docs, df, avg


def rank(query, prepared):
    docs, df, avg = prepared
    n = len(docs)
    q = WORD.findall(query.lower())
    scores = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(d) / avg))
        scores.append((s, i))
    scores.sort(reverse=True)
    return [i for s, i in scores if s > 0]
