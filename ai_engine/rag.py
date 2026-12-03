"""Local, source-grounded retrieval over assignment-authorised document chunks.

MVP retriever: TF-IDF cosine similarity in NumPy (no external services, no embeddings download).
Every hit carries its document and page/sheet reference. A FAISS/Chroma vector store with local
embeddings is a documented future extension behind the same `search()` interface.
"""
from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import Document, DocumentChunk

_TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("the of and to in a for is on at by with as from or be this that are an it its was were".split())


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOP and len(t) > 1]


def search(session: Session, assignment_id: int, query: str, k: int = 5) -> list[dict]:
    rows = session.execute(select(DocumentChunk, Document.filename)
                           .join(Document, Document.id == DocumentChunk.document_id)
                           .where(DocumentChunk.assignment_id == assignment_id)).all()
    if not rows or not query.strip():
        return []
    docs = [_tokens(c.text) for c, _ in rows]
    vocab = {t: i for i, t in enumerate(sorted({t for d in docs for t in d}))}
    df = Counter(t for d in docs for t in set(d))
    n = len(docs)
    idf = np.array([math.log((1 + n) / (1 + df[t])) + 1 for t in vocab])
    mat = np.zeros((n, len(vocab)))
    for i, d in enumerate(docs):
        for t, cnt in Counter(d).items():
            mat[i, vocab[t]] = cnt
    mat *= idf
    norms = np.linalg.norm(mat, axis=1)
    norms[norms == 0] = 1
    q = np.zeros(len(vocab))
    for t, cnt in Counter(_tokens(query)).items():
        if t in vocab:
            q[vocab[t]] = cnt * idf[vocab[t]]
    if not q.any():
        return []
    scores = mat @ q / (norms * np.linalg.norm(q))
    order = np.argsort(-scores)[:k]
    return [{"document": rows[i][1], "reference": rows[i][0].page_ref, "score": float(scores[i]),
             "text": rows[i][0].text[:600]} for i in order if scores[i] > 0]
