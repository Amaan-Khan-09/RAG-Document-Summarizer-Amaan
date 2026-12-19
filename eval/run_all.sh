#!/usr/bin/env bash
# Full end-to-end pass (resumable: every script skips work already in eval/results/).
# Needs: Ollama with llama3.2 + nomic-embed-text; GROQ_API_KEY in .env (judge only).
set -e
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
export EMBED_PROVIDER=ollama

# generator = the app's own local default (Ollama llama3.2)
export LLM_PROVIDER=ollama
$PY eval/run_generation.py --mode baseline
$PY eval/run_generation.py --mode baseline --retrieval hybrid --tag _hybrid
$PY eval/run_generation.py --mode grounded --retrieval hybrid --tag _hybrid
$PY eval/run_generation.py --mode grounded
$PY eval/run_generation.py --mode closed_book

# judge = Groq openai/gpt-oss-120b (free tier: ~100 requests/day, so answers are batched)
export LLM_PROVIDER=groq GROQ_CHAT_MODEL=openai/gpt-oss-120b
$PY eval/run_judge.py --mode baseline
$PY eval/run_judge.py --mode grounded --tag _hybrid
$PY eval/make_report.py > /dev/null
echo ALL DONE
