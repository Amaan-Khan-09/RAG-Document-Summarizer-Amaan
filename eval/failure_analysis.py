"""Bucket every end-to-end failure by *why* it failed, so the write-up can say
what failed and why with counts instead of anecdotes.

For each answerable question in a generation file:
  ok                       answer correct
  retrieval-doc-miss       a gold document never reached the prompt
  retrieval-chunk-miss     right document(s) retrieved, but no chunk carries the evidence
  abstained-with-evidence  evidence WAS in the prompt but the model declined
  generation-wrong         evidence was in the prompt, model answered, answer incorrect
  correct-without-evidence answer correct although no evidence chunk was retrieved
                           (memorised knowledge or lucky near-miss)
For unanswerable questions: abstained / hallucinated.

Usage: python eval/failure_analysis.py [stem ...]   (default: baseline grounded_hybrid)
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common as C  # noqa: E402


def main():
    stems = sys.argv[1:] or ["baseline", "baseline_hybrid", "grounded", "grounded_hybrid"]
    corpus = C.load_corpus()
    qs = {q["id"]: q for q in C.load_questions()}
    spans = {i: [C.locate_gold(corpus, g) for g in q["gold"]] for i, q in qs.items() if q["gold"]}
    report = {}
    for stem in stems:
        path = C.OUT / f"gen_{stem}.jsonl"
        if not path.exists():
            continue
        cats, ids = Counter(), {}
        for line in path.read_text(encoding="utf-8").splitlines():
            g = json.loads(line)
            q = qs[g["id"]]
            abst = C.is_abstention(g["answer"])
            if q["type"] == "unanswerable":
                cat = "unanswerable-abstained" if abst else "unanswerable-HALLUCINATED"
            else:
                doc_hit, ev_hit, _ = C.retrieval_outcome(corpus, g["chunks"], spans[g["id"]])
                correct = C.answer_correct(g["answer"], q["answer_keys"])
                if correct:
                    cat = "ok" if ev_hit else "correct-without-evidence"
                elif not doc_hit:
                    cat = "retrieval-doc-miss"
                elif not ev_hit:
                    cat = "retrieval-chunk-miss"
                elif abst:
                    cat = "abstained-with-evidence"
                else:
                    cat = "generation-wrong"
            cats[cat] += 1
            ids.setdefault(cat, []).append(g["id"])
        report[stem] = {"counts": dict(cats), "ids": ids}
        print(f"\n== {stem}")
        for c, n in sorted(cats.items(), key=lambda kv: -kv[1]):
            print(f"  {c:28s} {n:3d}   {' '.join(ids[c]) if c not in ('ok',) else ''}")
    (C.OUT / "failures.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
