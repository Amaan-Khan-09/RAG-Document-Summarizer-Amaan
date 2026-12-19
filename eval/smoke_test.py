"""Fast offline checks (no Ollama, no API keys): prompt identity, BM25, hybrid
fusion wiring and session scoping. Run: python eval/smoke_test.py"""
import os, sys, tempfile
os.environ.setdefault("LLM_PROVIDER", "ollama"); os.environ.setdefault("EMBED_PROVIDER", "ollama")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import hashlib
import rag_engine as R

def fake_embed(text, task_type=None):          # deterministic hashed bag-of-words vector
    v = [0.0] * 64
    for w in R._tokenize(text):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
    return v

chunks = [{"filename": "a.txt", "text": "AAA"}, {"filename": "b.txt", "text": "BBB"}]
p = R.build_prompt("Q?", chunks)                       # baseline + follow-ups == original app prompt
assert p.startswith("Based on the following context from multiple documents") and "FOLLOWUP_QUESTIONS:" in p
assert "[Source: a.txt]" in R.build_prompt("Q?", chunks, "grounded", False)
assert "FOLLOWUP" not in R.build_prompt("Q?", chunks, "baseline", False)

eng = R.RAGEngine(tempfile.mkdtemp(), embed_fn=fake_embed, retrieval_mode="hybrid")
eng.index_text("The raise statement uses __traceback__. " * 40, "pep-1.txt", "s1")
eng.index_text("Unique token zebra123 appears only here. " * 40, "pep-2.txt", "s1")
eng.index_text("Other session document about zebra123.", "pep-3.txt", "s2")
top = eng.retrieve("what about zebra123?", "s1", 3)
assert top[0]["filename"] == "pep-2.txt", top[0]["filename"]
assert all(c["filename"] != "pep-3.txt" for c in top), "session isolation broken"
eng.retrieval_mode = "dense"
assert eng.retrieve("what about zebra123?", "s1", 3)
print("smoke test OK")
