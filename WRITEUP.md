# RAG Answer Quality Lab: what failed and why

**Setup.** The existing app (chunk 1000/200, cosine store, `nomic-embed-text`) over 24 near-duplicate Python PEPs. 64 questions: 52 answerable (verbatim, machine-checked gold evidence) and 12 unanswerable. Generator: Ollama `llama3.2`, k=5. Judge: Groq `gpt-oss-120b`. Tables: [eval/RESULTS.md](eval/RESULTS.md).

## What failed, and why (baseline)

Evidence hit@5 **0.65**; correct 65%; faithful 63% (31/49 attempted answers, judge).

1. **Retrieval misses, 13/52.** Dense embeddings blur near-neighbour PEPs (3109/3110/3134) and carry no signal for identifiers or metadata ("Who is the author of PEP 3106?"): every PEP's header chunk looks alike.
2. **Unanswerable questions answered anyway, 4/12.** The prompt never allows declining, so the model invents text.
3. **Unfaithful answers with evidence retrieved, 5/52**, e.g. an invented `$PYTHONENABLECACHEDIR` for PEP 3147. Chunks also carry no source file name, yet the prompt asks the model to "cite which document".
4. **5 "correct" answers had no evidence retrieved**: lucky matches (closed-book the model gets only 4/52).

## What I changed, and re-measured

| retrieval / prompt | correct | unanswerable answered anyway | wrongly abstained |
|---|---|---|---|
| dense / original | 65% | 4/12 | 8% |
| hybrid / original | 77% | 5/12 | 6% |
| dense / grounded | 58% | 0/12 | 27% |
| **hybrid / grounded** | **81%** | **0/12** | 17% |

- **Hybrid retrieval** (BM25 + dense, rank fusion): evidence hit@5 0.65 to **0.81**. It fixes identifier and near-neighbour misses, not invented answers.
- **Grounded prompt** (source-labelled chunks, "use only the context, else say you don't know"): removes invented answers, but on weak dense retrieval alone it mostly makes the model decline (58%). Together: faithfulness **63% to 84%**.
- Chunk size is not the lever (hybrid hit@5 0.79 / 0.81 / 0.81 for 500 / 1000 / 1500 chars).
- Hybrid is now the default; grounded is opt-in (`PROMPT_MODE=grounded`) since it costs 17% false abstentions.

## What still fails

Metadata questions (s34, n04, m03): header chunks outvote one keyword hit (untried: a header index). Also 9/52 false abstentions under the grounded prompt, and a weak generator that sometimes picks the wrong example despite the evidence (s01).

## Limits

- n=52 is about ±11 points; "4/12 to 0/12" is four questions. One run per configuration.
- I chose hybrid after reading these failures on the same set (nothing tuned): not held-out.
- Faithfulness is an LLM judge; I hand-checked 8 verdicts (all agreed), a small audit. 12 unanswerable answers went unjudged when the free quota ended; abstention uses a phrase rule everywhere.
- My first abstention rule missed phrasings like "does not explicitly mention" and overstated baseline hallucination as 8/12; the fixed rule applies to all runs and agrees with the judge on 59/64 answers.

*Built with Claude Code (Sonnet 5.5); numbers come from the result files. See the README disclosure.*
