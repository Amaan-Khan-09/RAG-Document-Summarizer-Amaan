"""Faithfulness judging pass (LLM-as-judge), separate from generation.

For each generated answer the judge sees ONLY the retrieved context and the
answer, and must list the factual claims in the answer and mark each one as
supported / unsupported by that context. It also reports whether the answer
abstains (says it cannot answer). Verdicts are cached in results/judge_*.jsonl.

  answer is faithful  <=>  it makes >=1 claim and every claim is supported,
                           OR it abstains.
  claim-level rate    =   supported claims / all claims.

Caveat (also in the write-up): the judge is a model, so scores are estimates;
a hand-audit of a sample is reported in WRITEUP.md.

Usage:
  LLM_PROVIDER=groq GROQ_CHAT_MODEL=openai/gpt-oss-120b python eval/run_judge.py --mode baseline
"""
import argparse
import json
import os
import re
import sys
import time

os.environ.setdefault("LLM_PROVIDER", "groq")
os.environ.setdefault("EMBED_PROVIDER", "ollama")
sys.path.insert(0, os.path.dirname(__file__))
import common as C  # noqa: E402
import llm_provider  # noqa: E402
from run_generation import generate_with_patience  # noqa: E402

BATCH = 2  # items per request: the free Groq tier allows only ~100 requests/day

JUDGE_PROMPT = """You are a strict fact-checker for a retrieval-augmented QA system.

You will be given {n} independent ITEMS. Each has a CONTEXT (the only evidence the system was allowed to use), a QUESTION, and the system's ANSWER. Judge each item on its own.

For each item:
1. If the ANSWER says it cannot answer / does not know / the context lacks the information, set "abstained": true and "claims": [].
2. Otherwise list every distinct factual claim the ANSWER makes that is relevant to the question (max 4). For each claim decide whether the CONTEXT explicitly states it or directly entails it ("supported": true). A claim that is true in the real world but NOT stated in the CONTEXT is unsupported. Ignore citations of file names.

Return ONLY a JSON object, no prose, no code fences:
{{"items": [{{"item": 1, "abstained": <true|false>, "claims": [{{"claim": "<short text>", "supported": <true|false>}}]}}, ...]}}

{items}
"""

ITEM = """===== ITEM {i} =====
CONTEXT:
{context}

QUESTION: {question}

ANSWER: {answer}
"""


def parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["baseline", "grounded", "closed_book"])
    ap.add_argument("--tag", default="")
    args = ap.parse_args()

    questions = {q["id"]: q for q in C.load_questions()}
    gen_path = C.OUT / f"gen_{args.mode}{args.tag}.jsonl"
    gens = [json.loads(l) for l in gen_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    out_path = C.OUT / f"judge_{args.mode}{args.tag}.jsonl"
    done = set()
    if out_path.exists():
        done = {json.loads(l)["id"] for l in out_path.read_text(encoding="utf-8").splitlines() if l.strip()}
    judge_model = llm_provider.GROQ_CHAT_MODEL if llm_provider.CHAT_PROVIDER == "groq" else llm_provider.GEMINI_CHAT_MODEL
    todo = [g for g in gens if g["id"] not in done]
    print(f"judge {args.mode}: {len(done)} done, {len(todo)} to go (judge={judge_model})", flush=True)
    with open(out_path, "a", encoding="utf-8") as f:
        for start in range(0, len(todo), BATCH):
            batch = todo[start:start + BATCH]
            items = ""
            for i, g in enumerate(batch, 1):
                q = questions[g["id"]]
                context = "\n\n".join(f"[{c['filename']}]\n{c['text']}" for c in g["chunks"]) or "(no context was provided)"
                items += ITEM.format(i=i, context=context, question=q["question"], answer=g["answer"]) + "\n"
            prompt = JUDGE_PROMPT.format(n=len(batch), items=items)
            parsed = None
            for attempt in range(3):
                raw = generate_with_patience(prompt)
                try:
                    parsed = {int(it["item"]): it for it in parse_json(raw)["items"]}
                    if all(i in parsed for i in range(1, len(batch) + 1)):
                        break
                    parsed = None
                except Exception:  # noqa: BLE001
                    parsed = None
                time.sleep(1)
            for i, g in enumerate(batch, 1):
                v = parsed[i] if parsed else None
                if v is not None:
                    v = {"abstained": bool(v.get("abstained")), "claims": v.get("claims") or []}
                rec = {"id": g["id"], "judge_model": judge_model, "verdict": v}
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                print(f"  {g['id']} {'ok' if v else 'UNPARSEABLE'}", flush=True)
            f.flush()


if __name__ == "__main__":
    main()
