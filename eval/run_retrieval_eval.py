"""Retrieval-only evaluation: no LLM involved, so it is cheap, deterministic
and reproducible offline (needs local Ollama with nomic-embed-text).

For every chunking configuration it indexes the 24-PEP corpus through the
real RAGEngine, runs every *answerable* question, and reports
  doc hit@k        all gold documents appear in the top-k chunks
  evidence hit@k   a top-k chunk covers >=50% of every gold evidence quote
  MRR              reciprocal rank of the first evidence-bearing chunk

Usage:  EMBED_PROVIDER=ollama python eval/run_retrieval_eval.py
"""
import json
import os
import sys
import time

os.environ.setdefault("EMBED_PROVIDER", "ollama")
os.environ.setdefault("LLM_PROVIDER", "ollama")
sys.path.insert(0, os.path.dirname(__file__))
import common as C  # noqa: E402

CONFIGS = [(500, 100), (1000, 200), (1500, 300)]   # (chunk_size, overlap); 1000/200 = the app default
KS = [1, 3, 5, 8]


def main():
    corpus = C.load_corpus()
    questions = [q for q in C.load_questions() if q["type"] != "unanswerable"]
    spans = {q["id"]: [C.locate_gold(corpus, g) for g in q["gold"]] for q in questions}
    emb = C.CachedEmbedder("ollama_nomic")
    rows, per_q = [], []
    for size, overlap in CONFIGS:
        t0 = time.time()
        eng = C.build_engine(corpus, size, overlap, emb)
        n_chunks = eng.collection.count()
        print(f"[{size}/{overlap}] indexed {n_chunks} chunks in {time.time()-t0:.0f}s", flush=True)
        for mode in ("dense", "hybrid"):
            eng.retrieval_mode = mode
            # retrieve once at the largest k, then slice for smaller k (ranking is identical)
            ranked = {q["id"]: eng.retrieve(q["question"], C.SESSION, max(KS)) for q in questions}
            for k in KS:
                by_type = {}
                for q in questions:
                    d, e, rr = C.retrieval_outcome(corpus, ranked[q["id"]][:k], spans[q["id"]])
                    for key in ("all", q["type"]):
                        s = by_type.setdefault(key, [0, 0, 0.0, 0])
                        s[0] += d; s[1] += e; s[2] += rr; s[3] += 1
                    if (size, overlap) == (1000, 200) and k == 5:
                        per_q.append({"id": q["id"], "type": q["type"], "retrieval": mode, "doc_hit": d,
                                      "evidence_hit": e, "top_files": [c["filename"] for c in ranked[q["id"]][:k]]})
                for key, (d, e, rr, n) in by_type.items():
                    rows.append({"chunk_size": size, "overlap": overlap, "chunks": n_chunks, "k": k,
                                 "retrieval": mode, "slice": key, "n": n, "doc_hit": d / n,
                                 "evidence_hit": e / n, "mrr": rr / n})
    emb.close()
    (C.OUT / "retrieval.json").write_text(json.dumps({"rows": rows, "per_question_1000_200_k5": per_q}, indent=1))
    print("\nretrieval chunk    k  n   doc_hit  evid_hit   MRR   (all answerable questions)")
    for r in rows:
        if r["slice"] == "all":
            print(f"{r['retrieval']:<8} {r['chunk_size']}/{r['overlap']:<4} {r['k']}  {r['n']}  {r['doc_hit']:.3f}    {r['evidence_hit']:.3f}    {r['mrr']:.3f}")


if __name__ == "__main__":
    main()
