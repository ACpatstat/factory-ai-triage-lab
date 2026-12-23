"""Pure-Python RAG Engine: Configurable Chunking + TF-IDF Cosine Similarity Retriever.

Zero external dependencies — uses only the Python standard library so every step
of chunking, tokenization, TF-IDF weighting, and cosine similarity is transparent
and inspectable.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "if", "in", "into", "is", "it", "its", "of", "on", "or", "that",
    "the", "their", "then", "there", "these", "this", "to", "was", "were",
    "when", "where", "which", "while", "with", "will", "may", "can", "all",
    "any", "each", "only", "after", "before", "during", "until", "must",
})

# Keep hyphenated fault codes (VDA-409, PLC-504, KLT-4314, T3L2-07) and underscored symbols (TRANSFER_ACK)
TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")


def tokenize(text: str) -> List[str]:
    """Tokenize text while preserving industrial codes and splitting compound parts as bonus tokens."""
    raw = TOKEN_RE.findall(text.lower())
    tokens: List[str] = []
    for tok in raw:
        if tok in STOPWORDS or len(tok) <= 1:
            continue
        tokens.append(tok)
        # Also index sub-parts of hyphen/underscore tokens (e.g. transfer_ack -> transfer, ack)
        if "-" in tok or "_" in tok:
            for part in re.split(r"[-_]", tok):
                if part and part not in STOPWORDS and len(part) > 1:
                    tokens.append(part)
    return tokens


@dataclass
class DocumentChunk:
    chunk_id: str
    source: str
    heading: str
    text: str
    word_count: int


@dataclass
class RetrievedChunk:
    chunk_id: str
    source: str
    heading: str
    text: str
    word_count: int
    score: float
    matched_terms: List[str]

    def to_dict(self) -> dict:
        return asdict(self)


def chunk_markdown(
    source: str,
    markdown_text: str,
    chunk_size: int = 80,
    chunk_overlap: int = 20,
) -> List[DocumentChunk]:
    """Split a Markdown SOP into overlapping word-window chunks while tracking headings."""
    if chunk_size < 15:
        raise ValueError("chunk_size must be >= 15 words")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size")

    # Parse sections by markdown headings so each chunk knows its nearest heading
    sections: List[Tuple[str, str]] = []
    current_heading = source
    buffer: List[str] = []

    for line in markdown_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            if buffer:
                sections.append((current_heading, "\n".join(buffer).strip()))
                buffer = []
            current_heading = stripped.lstrip("#").strip()
        elif stripped:
            buffer.append(stripped)
    if buffer:
        sections.append((current_heading, "\n".join(buffer).strip()))

    # Flatten into word stream with heading tags, then apply sliding window
    word_stream: List[Tuple[str, str]] = []
    for heading, body in sections:
        for w in f"{heading}: {body}".split():
            word_stream.append((w, heading))

    chunks: List[DocumentChunk] = []
    step = chunk_size - chunk_overlap
    idx = 0
    chunk_num = 0
    while idx < len(word_stream):
        window = word_stream[idx : idx + chunk_size]
        if not window:
            break
        heading = window[0][1]
        text = " ".join(w for w, _ in window)
        chunks.append(
            DocumentChunk(
                chunk_id=f"{source}#c{chunk_num}",
                source=source,
                heading=heading,
                text=text,
                word_count=len(window),
            )
        )
        chunk_num += 1
        if idx + chunk_size >= len(word_stream):
            break
        idx += step

    return chunks


class TfidfRagEngine:
    """Pure-Python TF-IDF + Cosine Similarity retriever over a directory of Markdown SOPs."""

    def __init__(
        self,
        kb_dir: str | Path,
        chunk_size: int = 80,
        chunk_overlap: int = 20,
    ) -> None:
        self.kb_dir = Path(kb_dir)
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.chunks: List[DocumentChunk] = []
        self.doc_freqs: Counter[str] = Counter()
        self.chunk_vectors: List[dict[str, float]] = []
        self.chunk_norms: List[float] = []
        self._build_index()

    def _build_index(self) -> None:
        md_files = sorted(self.kb_dir.glob("*.md"))
        if not md_files:
            raise FileNotFoundError(f"No markdown SOP files found in {self.kb_dir}")

        self.chunks = []
        for path in md_files:
            content = path.read_text(encoding="utf-8")
            self.chunks.extend(
                chunk_markdown(
                    source=path.name,
                    markdown_text=content,
                    chunk_size=self.chunk_size,
                    chunk_overlap=self.chunk_overlap,
                )
            )

        tokenized_chunks: List[List[str]] = [tokenize(c.text) for c in self.chunks]
        self.doc_freqs = Counter()
        for toks in tokenized_chunks:
            for term in set(toks):
                self.doc_freqs[term] += 1

        n_docs = len(self.chunks)
        self.chunk_vectors = []
        self.chunk_norms = []
        for toks in tokenized_chunks:
            tf = Counter(toks)
            total = max(len(toks), 1)
            vec: dict[str, float] = {}
            for term, count in tf.items():
                idf = math.log((n_docs + 1) / (self.doc_freqs[term] + 1)) + 1.0
                vec[term] = (count / total) * idf
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self.chunk_vectors.append(vec)
            self.chunk_norms.append(norm)

    def retrieve(self, query: str, top_k: int = 3) -> List[RetrievedChunk]:
        """Return the top-K most relevant SOP chunks with cosine similarity scores."""
        q_tokens = tokenize(query)
        if not q_tokens:
            return []

        n_docs = len(self.chunks)
        q_tf = Counter(q_tokens)
        q_total = len(q_tokens)
        q_vec: dict[str, float] = {}
        for term, count in q_tf.items():
            df = self.doc_freqs.get(term, 0)
            if df == 0:
                continue
            idf = math.log((n_docs + 1) / (df + 1)) + 1.0
            q_vec[term] = (count / q_total) * idf

        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if q_norm == 0.0:
            return []

        scored: List[Tuple[float, int, List[str]]] = []
        for idx, (c_vec, c_norm) in enumerate(zip(self.chunk_vectors, self.chunk_norms)):
            dot = 0.0
            matched: List[str] = []
            for term, q_w in q_vec.items():
                c_w = c_vec.get(term)
                if c_w is not None:
                    dot += q_w * c_w
                    matched.append(term)
            score = dot / (q_norm * c_norm)
            if score > 0.0:
                scored.append((score, idx, sorted(set(matched))))

        scored.sort(key=lambda item: (-item[0], self.chunks[item[1]].chunk_id))
        results: List[RetrievedChunk] = []
        for score, idx, matched in scored[: max(1, top_k)]:
            ch = self.chunks[idx]
            results.append(
                RetrievedChunk(
                    chunk_id=ch.chunk_id,
                    source=ch.source,
                    heading=ch.heading,
                    text=ch.text,
                    word_count=ch.word_count,
                    score=round(score, 4),
                    matched_terms=matched[:8],
                )
            )
        return results

    def list_sources(self) -> List[str]:
        return sorted({c.source for c in self.chunks})


if __name__ == "__main__":
    engine = TfidfRagEngine(Path(__file__).parent / "knowledge_base")
    sample = "T3L2-07 DROP-04 VDA-409 deckOccupied=true loads=[] Ghost Load mismatch"
    hits = engine.retrieve(sample, top_k=3)
    print(f"Indexed {len(engine.chunks)} chunks across {len(engine.list_sources())} SOP docs.")
    for h in hits:
        print(f"  [{h.score:.4f}] {h.source} ({h.heading}) matched={h.matched_terms}")
