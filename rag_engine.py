# rag_engine.py


import os
from pypdf import PdfReader
from docx import Document
import hashlib
import math
import re
from concurrent.futures import ThreadPoolExecutor

import llm_provider
from vector_store import VectorStore

EMBED_WORKERS = 8
FOLLOWUP_MARKER = "FOLLOWUP_QUESTIONS:"

# Prompt style used by the live app. "baseline" is the original prompt;
# "grounded" labels every chunk with its source file and tells the model to say
# so when the context does not contain the answer. Selected by the eval lab
# (see eval/RESULTS.md); override with PROMPT_MODE in the environment.
PROMPT_MODE = os.getenv("PROMPT_MODE", "baseline")

# "dense" = embedding similarity only (original behaviour). "hybrid" fuses it
# with BM25 keyword ranking via reciprocal rank fusion; see eval/RESULTS.md.
RETRIEVAL_MODE = os.getenv("RETRIEVAL_MODE", "hybrid")
RRF_K = 60


def _tokenize(text):
    return re.findall(r"[a-z0-9_]+", text.lower())


def bm25_scores(query, docs, k1=1.5, b=0.75):
    """Plain Okapi BM25 of `query` against each text in `docs`."""
    toks = [_tokenize(d) for d in docs]
    n = len(toks)
    if n == 0:
        return []
    avgdl = sum(len(t) for t in toks) / n or 1.0
    df = {}
    for t in toks:
        for w in set(t):
            df[w] = df.get(w, 0) + 1
    q_terms = set(_tokenize(query))
    scores = []
    for t in toks:
        tf = {}
        for w in t:
            tf[w] = tf.get(w, 0) + 1
        sc = 0.0
        for w in q_terms:
            if w in tf:
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                sc += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(t) / avgdl))
        scores.append(sc)
    return scores


ABSTAIN_SENTENCE = "I don't know based on the provided documents."


def build_prompt(question, chunks, mode="baseline", followups=True):
    """Build the generation prompt from retrieved chunks.

    chunks: list of {"filename", "text"} in rank order.
    mode:   "baseline" (original behaviour, byte-identical when followups=True)
            or "grounded" (source-labelled context + abstain instruction).
    followups: append the FOLLOWUP_QUESTIONS trailer the chat UI parses.
               The eval harness passes False so the trailer is not judged.
    """
    trailer = (
        f' Then, on a new line, write exactly "{FOLLOWUP_MARKER}" followed by exactly 3 short '
        'follow-up questions the user could reasonably ask next about this document, each on '
        'its own line starting with "- ". Only ask about things the context above could '
        'plausibly answer.'
    ) if followups else ""

    if mode == "baseline":
        context = "\n\n".join(c["text"] for c in chunks)
        return f"""Based on the following context from multiple documents, answer the question accurately and concisely.

Context:
{context}

Question: {question}

Answer (be specific and cite which document if relevant).{trailer}"""

    if mode == "grounded":
        context = "\n\n".join(f"[Source: {c['filename']}]\n{c['text']}" for c in chunks)
        return f"""Answer the question using ONLY the context below. Each passage is labelled with the document it comes from.

Rules:
- Use only facts stated in the context. Do not use outside knowledge, even if you think you know the answer.
- If the context does not contain the answer, reply exactly: "{ABSTAIN_SENTENCE}"
- Be specific and concise, and name the source document(s) you used.

Context:
{context}

Question: {question}

Answer:{trailer}"""

    raise ValueError(f"unknown prompt mode: {mode}")


class RAGEngine:
    def __init__(self, persist_dir="./chroma_db", chunk_size=1000, overlap=200, embed_fn=None,
                 retrieval_mode=None):
        self.persist_dir = persist_dir
        self.collection = VectorStore(persist_dir)
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.retrieval_mode = retrieval_mode or RETRIEVAL_MODE
        # Injectable so the eval harness can cache embeddings; the app uses the default.
        self.embed_fn = embed_fn or llm_provider.embed

    def extract_text(self, filepath):
        """Extract text from PDF, DOCX, or TXT files"""
        ext = os.path.splitext(filepath)[1].lower()

        if ext == '.pdf':
            reader = PdfReader(filepath)
            text = ""
            for page in reader.pages:
                text += page.extract_text() + "\n"
            return text

        elif ext == '.docx':
            doc = Document(filepath)
            return "\n".join([para.text for para in doc.paragraphs])

        elif ext == '.txt':
            with open(filepath, 'r', encoding='utf-8') as f:
                return f.read()

        else:
            raise ValueError(f"Unsupported file type: {ext}")

    def chunk_text(self, text, chunk_size=1000, overlap=200):
        """Split text into overlapping chunks"""
        chunks = []
        start = 0
        text_len = len(text)

        while start < text_len:
            end = start + chunk_size
            chunk = text[start:end]

            if chunk.strip():
                chunks.append(chunk)

            start += (chunk_size - overlap)

        return chunks

    def add_document(self, filepath, filename, session_id):
        """Process and add document to vector database, scoped to session_id
        so one visitor's uploads are never visible to another (see
        _scoped_where's docstring).

        Raises ValueError if the file has no extractable text (e.g. a
        scanned/image-only PDF) so the caller can report a clear error
        instead of silently indexing zero chunks.
        """
        text = self.extract_text(filepath)

        if not text or not text.strip():
            raise ValueError(
                "No extractable text found in this file (it may be a scanned "
                "image, empty, or corrupted)."
            )

        return self.index_text(text, filename, session_id)

    def index_text(self, text, filename, session_id):
        """Chunk, embed and store already-extracted text (shared by uploads and
        the eval harness)."""
        chunks = self.chunk_text(text, self.chunk_size, self.overlap)
        # ids are namespaced by session so the same filename uploaded by two
        # different sessions never collides in the shared store.
        doc_id = hashlib.md5(f"{session_id}:{filename}".encode()).hexdigest()

        # Re-uploading a file with the same name previously crashed / silently
        # no-opped because collection.add() rejects ids that already exist.
        # Clear out any prior chunks for this filename (within this session
        # only) first so re-uploads are idempotent (upsert semantics at the
        # document level).
        self.collection.delete(where=self._scoped_where(session_id, filename=filename))

        # Dispatched concurrently on the client side. Measured on Ollama with
        # an 87-chunk PDF: this made ~no difference (34.5s vs 35.8s
        # sequential), because this machine's Ollama has
        # OLLAMA_NUM_PARALLEL=1, which serializes inference server-side
        # regardless of how many requests arrive at once. Left in place
        # (harmless there, and a real win both on a server configured with
        # OLLAMA_NUM_PARALLEL>1 and on Gemini, which does serve concurrent
        # requests) -- see README for the honest before/after numbers.
        embed_document_chunk = lambda chunk: self.embed_fn(chunk, task_type="RETRIEVAL_DOCUMENT")
        with ThreadPoolExecutor(max_workers=EMBED_WORKERS) as pool:
            embeddings = list(pool.map(embed_document_chunk, chunks))

        ids = [f"{doc_id}_{i}" for i in range(len(chunks))]
        documents = chunks
        metadatas = [
            {"filename": filename, "chunk_index": i, "session_id": session_id}
            for i in range(len(chunks))
        ]

        if ids:
            self.collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas,
            )

        return len(chunks)

    def retrieve(self, question, session_id, n_results=5, included_filenames=None):
        """Retrieval only: the top chunks for a question, best first, as
        [{filename, chunk_index, text, similarity}]. Used by the eval harness;
        the chat paths below run the same _search."""
        embedding = self.embed_fn(question, task_type="RETRIEVAL_QUERY")
        res = self._search(embedding, n_results, session_id, included_filenames, question=question)
        return [
            {"filename": m["filename"], "chunk_index": m["chunk_index"],
             "text": d, "similarity": 1 - dist}
            for d, m, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0])
        ]

    def query(self, question, session_id, n_results=5, included_filenames=None):
        """Query the vector database (non-streaming)."""
        if included_filenames is not None and not included_filenames:
            return None, []

        embedding = self.embed_fn(question, task_type="RETRIEVAL_QUERY")
        results = self._search(embedding, n_results, session_id, included_filenames, question=question)
        sources, prompt = self._sources_and_prompt(question, results)
        if prompt is None:
            return None, []

        return llm_provider.generate(prompt), sources

    def query_stream(self, question, session_id, n_results=5, included_filenames=None):
        """Query the vector database, yielding progress as it happens. Yields
        ("status", str) immediately before each real retrieval stage runs
        (not simulated -- these are the actual steps, in the actual order),
        then ("sources", list[dict]) once retrieval completes, then
        ("token", str) for each generated piece. Each source dict is
        {filename, snippet, similarity} so the UI can show *what* was
        actually retrieved, not just claim a filename was relevant.

        Retrieval is always scoped to session_id (see _scoped_where)."""
        if included_filenames is not None and not included_filenames:
            yield ("error", "No documents selected. Include at least one document to search.")
            return

        yield ("status", "Embedding your question...")
        embedding = self.embed_fn(question, task_type="RETRIEVAL_QUERY")

        yield ("status", "Searching indexed documents...")
        results = self._search(embedding, n_results, session_id, included_filenames, question=question)
        sources, prompt = self._sources_and_prompt(question, results)
        if prompt is None:
            yield ("error", "No documents found. Please upload documents first.")
            return

        yield ("sources", sources)
        yield ("status", "Generating answer...")

        # The model is asked (in the same prompt/call -- no extra request)
        # to append 3 follow-up questions after FOLLOWUP_MARKER. Tokens
        # stream in arbitrary-sized chunks, so the marker can land split
        # across two chunks; keep back only the minimal trailing slice that
        # could still be the start of the marker, and only release text once
        # it's provably clear of it.
        buffer = ""
        followup_text = ""
        marker_found = False
        for token in llm_provider.generate_stream(prompt):
            if marker_found:
                followup_text += token
                continue

            buffer += token
            if FOLLOWUP_MARKER in buffer:
                marker_found = True
                pre, _, post = buffer.partition(FOLLOWUP_MARKER)
                if pre:
                    yield ("token", pre)
                followup_text = post
                buffer = ""
                continue

            safe_len = len(buffer) - (len(FOLLOWUP_MARKER) - 1)
            if safe_len > 0:
                yield ("token", buffer[:safe_len])
                buffer = buffer[safe_len:]

        if not marker_found and buffer:
            yield ("token", buffer)

        questions = self._parse_followups(followup_text)
        if questions:
            yield ("suggestions", questions)

    @staticmethod
    def _parse_followups(text):
        """Best-effort parse of the model's follow-up-questions trailer --
        lenient about numbering/bullet style since smaller models don't
        always follow the requested "- " format exactly. Returns [] (never
        raises) if the model omitted the section entirely, so a model that
        ignores the instruction just yields no suggestions rather than
        breaking the answer."""
        questions = []
        for line in text.strip().splitlines():
            line = re.sub(r'^[\s\-•*]*(?:\d+[\.\)]\s*)?', '', line.strip()).strip()
            if line:
                questions.append(line)
        return questions[:3]

    def _search(self, embedding, n_results, session_id, included_filenames=None, question=None):
        """Retrieve the top matching chunks for an already-computed embedding,
        scoped to session_id. In "hybrid" mode the dense ranking is fused with
        a BM25 ranking of the question text (reciprocal rank fusion)."""
        where = self._scoped_where(
            session_id,
            filename={"$in": included_filenames} if included_filenames else None,
        )
        if self.retrieval_mode != "hybrid" or not question:
            return self.collection.query(
                query_embeddings=[embedding],
                n_results=n_results,
                include=["documents", "metadatas", "distances"],
                where=where,
            )
        # Rank every in-scope chunk both ways (brute force, as the store already is).
        dense = self.collection.query(
            query_embeddings=[embedding], n_results=10 ** 9,
            include=["documents", "metadatas", "distances"], where=where,
        )
        docs, metas, dists = dense["documents"][0], dense["metadatas"][0], dense["distances"][0]
        lex = bm25_scores(question, docs)
        lex_rank = {i: r for r, i in enumerate(sorted(range(len(docs)), key=lambda i: -lex[i]))}
        fused = sorted(
            range(len(docs)),
            key=lambda i: -(1 / (RRF_K + i + 1) + (1 / (RRF_K + lex_rank[i] + 1) if lex[i] > 0 else 0)),
        )[:n_results]
        return {
            "documents": [[docs[i] for i in fused]],
            "metadatas": [[metas[i] for i in fused]],
            "distances": [[dists[i] for i in fused]],
        }

    @staticmethod
    def _scoped_where(session_id, **extra):
        """Build a `where` filter that always restricts to session_id, plus
        any other equality/$in conditions -- the one chokepoint every read
        and delete in this file goes through, so one visitor's documents can
        never be listed, searched, or deleted by another visitor's session."""
        where = {"session_id": session_id}
        for key, value in extra.items():
            if value is not None:
                where[key] = value
        return where

    def _sources_and_prompt(self, question, results):
        if not results['documents'][0]:
            return [], None

        # Keep the single best-scoring chunk per filename as its citation
        # snippet, so a source in the UI can show *what* was retrieved, not
        # just that the filename was involved somewhere.
        best_by_file = {}
        for doc, meta, distance in zip(
            results['documents'][0], results['metadatas'][0], results['distances'][0]
        ):
            filename = meta['filename']
            similarity = 1 - distance  # cosine distance -> similarity
            if filename not in best_by_file or similarity > best_by_file[filename]['similarity']:
                snippet = doc.strip().replace('\n', ' ')
                if len(snippet) > 220:
                    snippet = snippet[:220].rsplit(' ', 1)[0] + '...'
                best_by_file[filename] = {
                    "filename": filename,
                    "snippet": snippet,
                    "similarity": round(similarity, 3),
                }

        sources = sorted(best_by_file.values(), key=lambda s: -s['similarity'])

        chunks = [
            {"filename": meta["filename"], "text": doc}
            for doc, meta in zip(results["documents"][0], results["metadatas"][0])
        ]
        prompt = build_prompt(question, chunks, mode=PROMPT_MODE, followups=True)

        return sources, prompt

    def summarize(self, session_id, filename=None):
        """Generate summary of documents (non-streaming)."""
        prompt = self._build_summary_prompt(session_id, filename)
        if prompt is None:
            return "No documents found."

        return llm_provider.generate(prompt)

    def summarize_stream(self, session_id, filename=None):
        """Generate summary of documents, yielding tokens as they arrive."""
        prompt = self._build_summary_prompt(session_id, filename)
        if prompt is None:
            yield ("error", "No documents found.")
            return

        for token in llm_provider.generate_stream(prompt):
            yield ("token", token)

    def _build_summary_prompt(self, session_id, filename=None):
        results = self.collection.get(where=self._scoped_where(session_id, filename=filename))

        if not results['documents']:
            return None

        # Get more chunks for better summary
        sample_text = "\n".join(results['documents'][:20])

        return f"""Summarize the following document content in 5-7 bullet points, highlighting the main points and key information:

{sample_text}

Summary:"""

    def list_documents(self, session_id):
        """List distinct uploaded documents (within this session only) with
        their chunk counts."""
        results = self.collection.get(where=self._scoped_where(session_id))
        counts = {}
        for meta in results.get('metadatas', []) or []:
            filename = meta.get('filename', 'unknown')
            counts[filename] = counts.get(filename, 0) + 1
        return [
            {"filename": filename, "chunks": count}
            for filename, count in sorted(counts.items())
        ]

    def delete_document(self, filename, session_id):
        """Delete all chunks belonging to a single document in this session."""
        where = self._scoped_where(session_id, filename=filename)
        existing = self.collection.get(where=where)
        if not existing.get('ids'):
            return False
        self.collection.delete(where=where)
        return True

    def get_stats(self, session_id):
        """Get database statistics, scoped to this session."""
        results = self.collection.get(where=self._scoped_where(session_id))
        total_chunks = len(results.get('ids', []))
        total_documents = len(self.list_documents(session_id))
        return {"total_chunks": total_chunks, "total_documents": total_documents}

    def clear_all(self, session_id):
        """Delete every chunk belonging to this session."""
        existing_ids = self.collection.get(where=self._scoped_where(session_id)).get('ids', [])
        if existing_ids:
            self.collection.delete(ids=existing_ids)
