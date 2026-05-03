"""Pure-Python TF-IDF over a file corpus. Deterministic, no external deps.

We use this instead of embeddings so that scoring is reproducible from the same
RepoDNA — the savings dashboard and evidence packets demand determinism.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")


def tokenize(text: str) -> list[str]:
    out: list[str] = []
    for w in WORD_RE.findall(text):
        lw = w.lower()
        out.append(lw)
        # snake_case
        for part in lw.split("_"):
            if len(part) >= 3:
                out.append(part)
        # CamelCase
        for part in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)", w):
            lp = part.lower()
            if len(lp) >= 3:
                out.append(lp)
    return out


@dataclass
class TfidfIndex:
    df: Counter             # document frequency per term
    n_docs: int
    doc_vectors: dict[str, dict[str, float]]   # path -> {term: tfidf}
    doc_norms: dict[str, float]

    @classmethod
    def build(
        cls, repo_root: str | Path, files: Iterable[dict],
        *, max_bytes_per_file: int = 32_000,
    ) -> "TfidfIndex":
        root = Path(repo_root)
        df: Counter = Counter()
        per_doc: dict[str, Counter] = {}
        for f in files:
            if f.get("is_sensitive"):
                continue
            try:
                text = (root / f["path"]).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            toks = tokenize(text[:max_bytes_per_file] + " " + f["path"])
            if not toks:
                continue
            tf = Counter(toks)
            per_doc[f["path"]] = tf
            for term in tf.keys():
                df[term] += 1

        n = max(1, len(per_doc))
        doc_vectors: dict[str, dict[str, float]] = {}
        doc_norms: dict[str, float] = {}
        for path, tf in per_doc.items():
            length = sum(tf.values())
            vec: dict[str, float] = {}
            for term, count in tf.items():
                idf = math.log((n + 1) / (df[term] + 1)) + 1.0
                vec[term] = (count / length) * idf
            doc_vectors[path] = vec
            doc_norms[path] = math.sqrt(sum(v * v for v in vec.values())) or 1.0

        return cls(df=df, n_docs=n, doc_vectors=doc_vectors, doc_norms=doc_norms)

    def query_vector(self, query: str) -> dict[str, float]:
        toks = tokenize(query)
        if not toks:
            return {}
        tf = Counter(toks)
        length = sum(tf.values())
        vec: dict[str, float] = {}
        for term, count in tf.items():
            idf = math.log((self.n_docs + 1) / (self.df.get(term, 0) + 1)) + 1.0
            vec[term] = (count / length) * idf
        return vec

    def score(self, query: str) -> dict[str, float]:
        qv = self.query_vector(query)
        if not qv:
            return {}
        qn = math.sqrt(sum(v * v for v in qv.values())) or 1.0
        scores: dict[str, float] = {}
        for path, dv in self.doc_vectors.items():
            dot = 0.0
            # iterate over the smaller vector for speed
            small, large = (qv, dv) if len(qv) <= len(dv) else (dv, qv)
            for term, weight in small.items():
                if term in large:
                    dot += weight * large[term]
            if dot > 0:
                scores[path] = dot / (qn * self.doc_norms[path])
        return scores
