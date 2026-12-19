# RAG Answer Quality Lab: what failed and why

**Setup.** The existing RAG app (chunk 1000/200, numpy cosine store, Ollama `nomic-embed-text`) was run over 24 near-duplicate Python 3.x-era PEPs. 64 questions: 52 answerable (35 single-fact, 7 numeric, 10 multi-document) and 12 unanswerable. Every answerable question has verbatim gold evidence, machine-checked against the corpus. Generator: Ollama `llama3.2`, the app's own default, k=5. Judge: Groq `openai/gpt-oss-120b`, a different model family from the generator. Full tables: [`eval/RESULTS.md`](eval/RESULTS.md).

## Baseline (the app as it was)

| | |
|---|---|
| Evidence hit@5 (a top-5 chunk contains the gold evidence) | **0.65** (doc hit@5 0.88) |
| Answer correct | 34/52 (65%) |
| Answer faithful to retrieved context (judge) | 31/49 attempted answers (63%) |
| Unanswerable questions answered anyway instead of declined | **4/12 (33%)** |

## What failed, and why (baseline, counted by `eval/failure_analysis.py`)

1. **Retrieval misses: 13 of 52 answerable questions (25%).** 8 retrieved the right document but not the evidence chunk. 5 never retrieved the right document.
   - Dense embeddings blur near-neighbour PEPs, which share vocabulary (3109/3110/3134 on exceptions, 3147/3149 on `.pyc`/`.so`).
   - Questions about identifiers or metadata ("Who is the author of PEP 3106?", `__prepare__`) have no semantic signal. The header chunk of every PEP looks alike to an embedding, so the wrong PEPs' chunk 0 comes back.
2. **Unanswerable questions answered anyway: 4 of 12** (u04, u06, u07, u08). The original prompt never tells the model it may decline, so llama3.2 sometimes invents plausible text. Example: asked what PEP 572 proposes (not in the corpus), it answered with invented text about the `nonlocal` statement.
3. **Unfaithful answers even with the evidence retrieved: 5 questions** (s01, s10, s27, s30, m01). Example: for PEP 3147 it invented an environment variable `$PYTHONENABLECACHEDIR` (the real one is `PYTHONDONTWRITEBYTECODE`). Related: the retrieved chunks are not labelled with their source file, yet the prompt asks the model to "cite which document", so attribution is a guess (m10 credited PEP 3135 with `__qualname__`).
4. **Some "correct" answers were not grounded: 5.** The key strings matched although no evidence chunk was retrieved. Closed-book, the same model gets only 4/52 right, so this is mostly lucky near-misses rather than memorisation.

## What I changed, and re-measured (2x2 on the same 64 questions)

| retrieval / prompt | correct | hallucinated (unanswerable) | wrongly abstained (answerable) |
|---|---|---|---|
| dense / original (baseline) | 65% | 4/12 | 8% |
| **hybrid** / original | 77% | 5/12 | 6% |
| dense / **grounded** | 58% | 0/12 | 27% |
| hybrid / grounded | **81%** | **0/12** | 17% |

- **Hybrid retrieval** (BM25 + dense, reciprocal rank fusion) lifts evidence hit@5 from 0.65 to **0.81**. MRR goes from 0.49 to 0.67. It fixes the identifier and near-neighbour failures. It does not reduce hallucination (4/12 to 5/12, i.e. noise).
- **Grounded prompt** (source-labelled chunks, "use only the context, otherwise say you don't know") removes answered-anyway cases on unanswerable questions (4/12 to 0/12, and 5/12 to 0/12 with hybrid). With weak dense retrieval alone it costs recall: the model declines when the evidence is missing, so correctness falls to 58%. The two fixes work together: hybrid gives the grounded prompt something to be grounded in.
- Judge-scored faithfulness among attempted answers: **63% to 84%** (31/49 to 37/44).
- Chunk size is *not* the lever: with hybrid retrieval, evidence hit@5 is 0.79 / 0.81 / 0.81 for 500 / 1000 / 1500-character chunks. Larger k helps (hit@8 = 0.87).
- The app default is now hybrid retrieval (`RETRIEVAL_MODE`). The grounded prompt is opt-in (`PROMPT_MODE=grounded`), because it trades 17% false abstentions for zero hallucination, which is a product decision.

## What still fails

- **Metadata and near-neighbour questions** (s34, n04, m03): RRF lets the many "author/created" header chunks outvote a single strong lexical hit. A per-document header index or a lexical-weighted fusion is the likely fix. I did not try it.
- **Weak generator**: with the right document and evidence in the top 5 (s01), llama3.2 still answered with a different example (`def compare(...)`) that appears elsewhere in the retrieved context, instead of `sortwords`.
- **False abstentions: 9 of 52** under the grounded prompt (s02, s10, s19, ...). The model says "I don't know" when the evidence is present but spread across chunks.

## Honest limits

- n=52 answerable questions: a 95% interval is roughly ±11 points, so the 65-to-77 retrieval-only gap is suggestive. The 0.65 to 0.81 retrieval change is large enough to trust the direction. The 4/12 to 0/12 hallucination change is only 4 questions.
- The hybrid fix was chosen after reading the baseline failures on this same question set. No parameters were tuned (RRF k=60 and BM25 k1=1.5, b=0.75 are textbook defaults), but this is not a held-out test.
- Single run per configuration at Ollama's default temperature, so there is run-to-run noise.
- Faithfulness comes from an LLM judge. I hand-checked 8 sampled verdicts (4 flagged unfaithful, 4 faithful) and agreed with all 8. That is a small audit, not a validation. 12 judge calls (unanswerable answers under grounded+hybrid) were skipped when the free-tier token quota ran out; abstention is scored by a deterministic phrase rule for every configuration. I widened that rule after reading baseline outputs: the first version missed phrasings such as "does not explicitly mention" and wrongly counted 8/12 baseline answers as hallucinations. The widened rule is applied identically to every configuration and agrees with the judge on 59/64 baseline and 51/52 grounded+hybrid answers.
- "Correct" is a key-string match. It can pass answers that mention the right token for the wrong reason (see failure 4).
- Groq's free tier allowed only 100 requests/day per model, so the first generator run (`gpt-oss-20b`) stopped partway. Its partial results are kept as a labelled side table.

## AI assistance (see also README)

Built on the AI-native track with Claude Code (Claude Sonnet 5.5). It wrote the eval harness, the question set, the hybrid retrieval and prompt-builder changes, and drafts of this document. I reviewed the changes, ran everything, and the numbers above come from the result files, not from the model's text.
