"""End-to-end generation pass.

For every question (answerable + unanswerable) it retrieves the top-k chunks
with the real RAGEngine, builds the prompt with rag_engine.build_prompt and
asks the generator model. Results are appended to results/gen_<mode>.jsonl one
line at a time, so an interrupted run (rate limit, closed laptop) resumes
where it stopped.

Modes
  baseline     the original app prompt (unlabelled context)
  grounded     source-labelled context + "say you don't know" instruction
  closed_book  no retrieval at all: the model answers from memory

Usage:
  LLM_PROVIDER=groq EMBED_PROVIDER=ollama python eval/run_generation.py --mode baseline
"""
import argparse
import json
import os
import sys
import time

os.environ.setdefault("EMBED_PROVIDER", "ollama")
os.environ.setdefault("LLM_PROVIDER", "groq")
sys.path.insert(0, os.path.dirname(__file__))
import common as C  # noqa: E402
import llm_provider  # noqa: E402
from rag_engine import build_prompt  # noqa: E402


def generate_with_patience(prompt, tries=8):
    """llm_provider already retries 429s briefly; free tiers also have a
    per-minute token cap, so back off for longer here."""
    for i in range(tries):
        try:
            return llm_provider.generate(prompt)
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if "429" in msg or "rate" in msg.lower():
                if "per day" in msg.lower() or "TPD" in msg:
                    raise SystemExit(f"daily quota exhausted: {msg[:200]}")
                wait = 20 * (i + 1)
                print(f"  rate limited, sleeping {wait}s", flush=True)
                time.sleep(wait)
                continue
            raise
    raise RuntimeError("gave up after repeated rate limits")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["baseline", "grounded", "closed_book"])
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--chunk-size", type=int, default=1000)
    ap.add_argument("--overlap", type=int, default=200)
    ap.add_argument("--retrieval", default="dense", choices=["dense", "hybrid"])
    ap.add_argument("--tag", default="")
    args = ap.parse_args()

    corpus = C.load_corpus()
    questions = C.load_questions()
    out_path = C.OUT / f"gen_{args.mode}{args.tag}.jsonl"
    done = set()
    if out_path.exists():
        done = {json.loads(l)["id"] for l in out_path.read_text(encoding="utf-8").splitlines() if l.strip()}
    todo = [q for q in questions if q["id"] not in done]
    print(f"{args.mode}: {len(done)} done, {len(todo)} to go", flush=True)
    if not todo:
        return

    eng = None
    if args.mode != "closed_book":
        emb = C.CachedEmbedder("ollama_nomic")
        eng = C.build_engine(corpus, args.chunk_size, args.overlap, emb, args.retrieval)

    model = {"groq": llm_provider.GROQ_CHAT_MODEL, "gemini": llm_provider.GEMINI_CHAT_MODEL}.get(llm_provider.CHAT_PROVIDER, "llama3.2")
    with open(out_path, "a", encoding="utf-8") as f:
        for q in todo:
            chunks = []
            if args.mode == "closed_book":
                prompt = ("Answer the following question about Python Enhancement Proposals concisely, "
                          "from your own knowledge. If you do not know, say you don't know.\n\n"
                          f"Question: {q['question']}\n\nAnswer:")
            else:
                chunks = eng.retrieve(q["question"], C.SESSION, args.k)
                prompt = build_prompt(q["question"], chunks, mode=args.mode, followups=False)
            t0 = time.time()
            answer = generate_with_patience(prompt)
            rec = {"id": q["id"], "mode": args.mode, "model": model, "k": args.k, "retrieval": args.retrieval,
                   "answer": answer, "latency_s": round(time.time() - t0, 2),
                   "chunks": [{"filename": c["filename"], "chunk_index": c["chunk_index"], "text": c["text"]} for c in chunks]}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(f"  {q['id']} ok ({rec['latency_s']}s)", flush=True)
    if eng is not None:
        emb.close()


if __name__ == "__main__":
    main()
