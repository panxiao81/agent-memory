import json
import sys
import time
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "dataset.json").read_text())
FTS = json.loads((HERE / "results.json").read_text())
K = 5

MODELS = {
    "qwen3-0.6b": dict(name="Qwen/Qwen3-Embedding-0.6B", q_kw={"prompt_name": "query"}, d_kw={}),
    "embeddinggemma": dict(name="google/embeddinggemma-300m", q_kw={"prompt_name": "query"}, d_kw={"prompt_name": "document"}),
    "bge-m3": dict(name="BAAI/bge-m3", q_kw={}, d_kw={}),
}


def metrics(rows):
    hit = mrr = 0.0
    for got, rel in rows:
        rel = set(rel)
        hit += any(g in rel for g in got[:K])
        mrr += next((1 / (i + 1) for i, g in enumerate(got[:K]) if g in rel), 0)
    n = len(rows)
    return hit / n, mrr / n


def rrf(*lists, k=60):
    score = {}
    for lst in lists:
        for rank, doc in enumerate(lst):
            score[doc] = score.get(doc, 0) + 1 / (k + rank + 1)
    return [d for d, _ in sorted(score.items(), key=lambda x: -x[1])]


def main(selected):
    ids = [m["id"] for m in DATA["memories"]]
    docs = [m["content"] for m in DATA["memories"]]
    queries = DATA["queries"]
    fts = {r["q"]: (r["got"] or []) for r in FTS["pgroonga"]}
    cats = sorted({q["cat"] for q in queries})

    def report(label, ranked):
        h, m = metrics([(ranked[q["q"]], q["rel"]) for q in queries])
        per = "  ".join(
            f"{c}={metrics([(ranked[q['q']], q['rel']) for q in queries if q['cat'] == c])[0]:.2f}" for c in cats)
        print(f"{label:<30}{h:>7.2f}{m:>7.2f}  {per}")

    print(f"{'config':<30}{'hit@5':>7}{'MRR':>7}")
    report("pgroonga (FTS only)", fts)
    for key in selected:
        spec = MODELS[key]
        try:
            t0 = time.time()
            model = SentenceTransformer(spec["name"], device="mps")
            load = time.time() - t0
            t0 = time.time()
            dv = model.encode(docs, normalize_embeddings=True, **spec["d_kw"])
            qv = model.encode([q["q"] for q in queries], normalize_embeddings=True, **spec["q_kw"])
            enc = time.time() - t0
        except Exception as e:
            print(f"{key:<30}FAILED: {type(e).__name__}: {str(e).splitlines()[0][:160]}")
            continue
        sims = qv @ dv.T
        vec = {q["q"]: [ids[j] for j in np.argsort(-sims[i])[:20]] for i, q in enumerate(queries)}
        report(f"{key} (vector only)", vec)
        report(f"{key} + pgroonga (RRF)", {q["q"]: rrf(vec[q["q"]], fts[q["q"]]) for q in queries})
        print(f"{'':<30}dim={dv.shape[1]} load={load:.1f}s encode={enc:.2f}s for {len(docs)+len(queries)} texts")


if __name__ == "__main__":
    main(sys.argv[1:] or list(MODELS))
