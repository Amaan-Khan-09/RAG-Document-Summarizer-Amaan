"""Shared helpers for the eval harness (corpus, questions, cached embeddings,
chunk-level gold matching, retrieval metrics)."""
import hashlib
import json
import os
import pickle
import re
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

CORPUS = HERE / "corpus"
CACHE = HERE / ".cache"
OUT = HERE / "results"
CACHE.mkdir(exist_ok=True)
OUT.mkdir(exist_ok=True)

try:  # keys live in the gitignored .env; never printed or logged
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
except ImportError:
    pass

SESSION = "eval"
EVIDENCE_OVERLAP = 0.5  # a chunk "contains" the evidence if it covers >=50% of the gold span


def load_corpus():
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(CORPUS.glob("pep-*.txt"))}


def load_questions():
    with open(HERE / "questions.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


# --------------------------------------------------------------------------
# Embedding cache: embeddings are deterministic for a given (model, text), so
# re-running an experiment (or another chunk config sharing chunks) is free.
class CachedEmbedder:
    def __init__(self, model_tag):
        import llm_provider
        self.llm = llm_provider
        self.path = CACHE / f"emb_{model_tag}.pkl"
        self.lock = threading.Lock()
        self.store = pickle.loads(self.path.read_bytes()) if self.path.exists() else {}
        self.dirty = 0

    def __call__(self, text, task_type="RETRIEVAL_DOCUMENT"):
        key = hashlib.sha1(f"{task_type}\x00{text}".encode()).hexdigest()
        with self.lock:
            hit = self.store.get(key)
        if hit is not None:
            return hit
        vec = self.llm.embed(text, task_type=task_type)
        with self.lock:
            self.store[key] = vec
            self.dirty += 1
            if self.dirty >= 50:
                self._flush()
        return vec

    def _flush(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_bytes(pickle.dumps(self.store))
        os.replace(tmp, self.path)
        self.dirty = 0

    def close(self):
        with self.lock:
            self._flush()


def build_engine(corpus, chunk_size, overlap, embedder, retrieval_mode="dense"):
    """Index the corpus with the *real* RAGEngine pipeline in a temp store."""
    from rag_engine import RAGEngine
    tmp = tempfile.mkdtemp(prefix="rag_eval_")
    eng = RAGEngine(persist_dir=tmp, chunk_size=chunk_size, overlap=overlap, embed_fn=embedder,
                    retrieval_mode=retrieval_mode)
    for name, text in corpus.items():
        eng.index_text(text, name, SESSION)
    return eng


# --------------------------------------------------------------------------
def norm_ws(s):
    return re.sub(r"\s+", " ", s).strip()


def squash(s):
    """Whitespace-free form used to match chunk text against a quote."""
    return re.sub(r"\s+", "", s)


def locate_gold(corpus, gold):
    """Return (doc, start, end) char span of the gold quote in the *raw*
    document text, tolerant to whitespace differences."""
    text = corpus[gold["doc"]]
    q = squash(gold["quote"])
    # Walk the raw text keeping a map from squashed index -> raw index.
    idx, sq = [], []
    for i, ch in enumerate(text):
        if not ch.isspace():
            idx.append(i)
            sq.append(ch)
    sq = "".join(sq)
    pos = sq.find(q)
    if pos < 0:
        raise ValueError(f"gold quote not found in {gold['doc']}: {gold['quote'][:60]}")
    return gold["doc"], idx[pos], idx[pos + len(q) - 1] + 1


def chunk_span(corpus, chunk):
    """Raw-text char span of a retrieved chunk (chunks are verbatim slices)."""
    text = corpus[chunk["filename"]]
    s = text.find(chunk["text"])
    return (s, s + len(chunk["text"])) if s >= 0 else (0, 0)


def chunk_covers(corpus, chunk, span):
    doc, gs, ge = span
    if chunk["filename"] != doc:
        return False
    cs, ce = chunk_span(corpus, chunk)
    overlap = max(0, min(ce, ge) - max(cs, gs))
    return overlap / max(1, ge - gs) >= EVIDENCE_OVERLAP


def retrieval_outcome(corpus, chunks, spans):
    """For one answerable question and its ranked chunks, return
    doc_hit, evidence_hit (both: *all* gold items must be found), and the
    reciprocal rank of the first chunk that covers any gold evidence."""
    docs = {s[0] for s in spans}
    got_docs = {c["filename"] for c in chunks}
    doc_hit = docs <= got_docs
    ev_hit = all(any(chunk_covers(corpus, c, sp) for c in chunks) for sp in spans)
    rr = 0.0
    for rank, c in enumerate(chunks, 1):
        if any(chunk_covers(corpus, c, sp) for sp in spans):
            rr = 1.0 / rank
            break
    return doc_hit, ev_hit, rr


def answer_correct(answer, keys):
    a = (answer or "").lower()
    return all(any(alt.lower() in a for alt in group) for group in keys)


def is_abstention(answer):
    a = (answer or "").lower()
    pats = ["don't know", "do not know", "does not contain", "doesn't contain",
            "not contain", "no information", "not mentioned", "not provided",
            "not specified", "cannot be determined", "can't be determined",
            "not stated", "isn't mentioned", "is not mentioned", "not available in",
            "context does not", "not covered", "no mention", "unable to find",
            "not found in", "not explicitly", "does not mention", "doesn't mention",
            "not mention", "does not provide", "doesn't provide", "not provide", "cannot find",
            "can't find", "cannot verify", "can't verify", "unfortunately", "not enough information",
            "insufficient information", "no relevant", "can't provide", "cannot provide",
            "does not specify", "not specify", "no specific"]
    return any(p in a for p in pats)
