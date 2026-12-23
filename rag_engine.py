"""Pure-Python RAG Engine v2.0: Configurable Chunking + TF-IDF & Hybrid (BM25 + TF-IDF + Error-Code Boost).

Zero external dependencies — uses only the Python standard library so every step
of chunking, tokenization, TF-IDF cosine similarity, BM25 ranking, and industrial
error-code boosting is transparent and inspectable.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "if", "in", "into", "is", "it", "its", "of", "on", "or", "that",
    "the", "their", "then", "there", "these", "this", "to", "was", "were",
    "when", "where", "which", "while", "with", "will", "may", "can", "all",
    "any", "each", "only", "after", "before", "during", "until", "must",
})

# Keep hyphenated fault codes (VDA-409, PLC-504, ZLK-704, SAF-310) and underscored symbols (TRANSFER_ACK)
TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*")
FAULT_CODE_TOKEN_RE = re.compile(
    r"\b(?:vda|plc|nav|bat|wms|mat|zlk|top|wif|and|shf|saf)-\d{3}\b"
)
DOMAIN_SYMBOL_RE = re.compile(
    r"\b(?:zone-[ab]|esd-bin-c|klt-4314|isa-18\.2|loto|ossd|e-stop|estop|"
    r"transfer_ack|plc_ready|clear_load_local|scan_lpn_rfid|bind_load_to_ledger|"
    r"hitch_pin_locked|hold-01|802\.11r|mqtt|profinet|amcl)\b"
)


def tokenize(text: str) -> List[str]:
    """Tokenize text while preserving industrial codes and splitting compound parts as bonus tokens."""
    raw = TOKEN_RE.findall(text.lower())
    tokens: List[str] = []
    for tok in raw:
        if tok in STOPWORDS or len(tok) <= 1:
            continue
        tokens.append(tok)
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
    tfidf_score: float = 0.0
    bm25_score: float = 0.0
    code_boost: float = 0.0
    retriever_mode: str = "tfidf"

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
        self.tokenized_chunks: List[List[str]] = []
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

        self.tokenized_chunks = [tokenize(c.text) for c in self.chunks]
        self.doc_freqs = Counter()
        for toks in self.tokenized_chunks:
            for term in set(toks):
                self.doc_freqs[term] += 1

        n_docs = len(self.chunks)
        self.chunk_vectors = []
        self.chunk_norms = []
        for toks in self.tokenized_chunks:
            tf = Counter(toks)
            total = max(len(toks), 1)
            vec: dict[str, float] = {}
            for term, count in tf.items():
                idf = math.log((n_docs + 1) / (self.doc_freqs[term] + 1)) + 1.0
                vec[term] = (count / total) * idf
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self.chunk_vectors.append(vec)
            self.chunk_norms.append(norm)

    def _tfidf_scores(self, query: str) -> Tuple[List[float], List[List[str]]]:
        q_tokens = tokenize(query)
        n_docs = len(self.chunks)
        if not q_tokens or n_docs == 0:
            return [0.0] * n_docs, [[] for _ in range(n_docs)]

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
        if q_norm == 0:
            return [0.0] * n_docs, [[] for _ in range(n_docs)]

        scores: List[float] = []
        matches: List[List[str]] = []
        for c_vec, c_norm in zip(self.chunk_vectors, self.chunk_norms):
            dot = 0.0
            matched: List[str] = []
            for term, q_w in q_vec.items():
                c_w = c_vec.get(term)
                if c_w is not None:
                    dot += q_w * c_w
                    matched.append(term)
            scores.append(dot / (q_norm * c_norm))
            matches.append(sorted(set(matched)))
        return scores, matches

    def retrieve(self, query: str, top_k: int = 3) -> List[RetrievedChunk]:
        """Return the top-K most relevant SOP chunks with TF-IDF cosine similarity scores."""
        scores, matches = self._tfidf_scores(query)
        scored: List[Tuple[float, int, List[str]]] = [
            (s, idx, m) for idx, (s, m) in enumerate(zip(scores, matches)) if s > 0.0
        ]
        scored.sort(key=lambda item: (-item[0], self.chunks[item[1]].chunk_id))

        results: List[RetrievedChunk] = []
        for score, idx, matched in scored[:top_k]:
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
                    tfidf_score=round(score, 4),
                    bm25_score=0.0,
                    code_boost=0.0,
                    retriever_mode="tfidf",
                )
            )
        return results

    def list_sources(self) -> List[str]:
        return sorted({c.source for c in self.chunks})

    def get_source_documents(self) -> List[dict]:
        docs = []
        for path in sorted(self.kb_dir.glob("*.md")):
            docs.append({
                "name": path.name,
                "content": path.read_text(encoding="utf-8"),
            })
        return docs


class HybridRagEngine(TfidfRagEngine):
    """Pure-Python Hybrid Retriever: BM25 + TF-IDF Cosine + Industrial Error-Code Boost."""

    def __init__(
        self,
        kb_dir: str | Path,
        chunk_size: int = 80,
        chunk_overlap: int = 20,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.tf_maps: List[Counter[str]] = []
        self.doc_lens: List[int] = []
        self.avgdl: float = 1.0
        self.chunk_fault_codes: List[frozenset[str]] = []
        self.chunk_domain_symbols: List[frozenset[str]] = []
        super().__init__(kb_dir=kb_dir, chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    def _build_index(self) -> None:
        super()._build_index()
        self.tf_maps = [Counter(toks) for toks in self.tokenized_chunks]
        self.doc_lens = [len(toks) for toks in self.tokenized_chunks]
        self.avgdl = (sum(self.doc_lens) / len(self.doc_lens)) if self.doc_lens else 1.0
        self.chunk_fault_codes = [
            frozenset(FAULT_CODE_TOKEN_RE.findall(c.text.lower())) for c in self.chunks
        ]
        self.chunk_domain_symbols = [
            frozenset(DOMAIN_SYMBOL_RE.findall(c.text.lower())) for c in self.chunks
        ]

    def _bm25_scores(self, query: str) -> List[float]:
        q_tokens = tokenize(query)
        n_docs = len(self.chunks)
        if not q_tokens or n_docs == 0:
            return [0.0] * n_docs

        q_terms = sorted(set(q_tokens))
        scores = [0.0] * n_docs
        for term in q_terms:
            df = self.doc_freqs.get(term, 0)
            if df == 0:
                continue
            idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
            for i, tf_map in enumerate(self.tf_maps):
                tf = tf_map.get(term, 0)
                if tf == 0:
                    continue
                dl = self.doc_lens[i]
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / max(self.avgdl, 1.0)))
                scores[i] += idf * ((tf * (self.k1 + 1.0)) / max(denom, 1e-9))
        return scores

    def retrieve(self, query: str, top_k: int = 3, mode: str = "hybrid") -> List[RetrievedChunk]:
        """Retrieve top-K SOP chunks using 'hybrid' (BM25 + TF-IDF + Code Boost) or 'tfidf'."""
        if mode == "tfidf":
            return super().retrieve(query, top_k=top_k)

        tfidf_raw, matches = self._tfidf_scores(query)
        bm25_raw = self._bm25_scores(query)
        max_bm25 = max(bm25_raw) if bm25_raw else 0.0

        q_low = query.lower()
        q_codes = set(FAULT_CODE_TOKEN_RE.findall(q_low))
        q_symbols = set(DOMAIN_SYMBOL_RE.findall(q_low))

        scored: List[Tuple[float, int, float, float, float, List[str]]] = []
        for idx in range(len(self.chunks)):
            tf_s = tfidf_raw[idx]
            bm_norm = (bm25_raw[idx] / max_bm25) if max_bm25 > 0.0 else 0.0

            code_hits = q_codes & self.chunk_fault_codes[idx]
            sym_hits = q_symbols & self.chunk_domain_symbols[idx]
            boost = min(0.70, 0.35 * len(code_hits)) + min(0.24, 0.08 * len(sym_hits))

            combined = (0.45 * tf_s) + (0.55 * bm_norm) + boost
            if combined > 0.0:
                merged_terms = sorted(set(matches[idx]) | code_hits | sym_hits)
                scored.append((combined, idx, tf_s, bm_norm, boost, merged_terms))

        scored.sort(key=lambda item: (-item[0], self.chunks[item[1]].chunk_id))
        results: List[RetrievedChunk] = []
        for combined, idx, tf_s, bm_norm, boost, merged_terms in scored[:top_k]:
            ch = self.chunks[idx]
            results.append(
                RetrievedChunk(
                    chunk_id=ch.chunk_id,
                    source=ch.source,
                    heading=ch.heading,
                    text=ch.text,
                    word_count=ch.word_count,
                    score=round(combined, 4),
                    matched_terms=merged_terms[:8],
                    tfidf_score=round(tf_s, 4),
                    bm25_score=round(bm_norm, 4),
                    code_boost=round(boost, 4),
                    retriever_mode="hybrid",
                )
            )
        return results


def compare_chunking_configs(
    kb_dir: str | Path,
    query: str,
    config_a: Dict[str, int],
    config_b: Dict[str, int],
    mode: str = "hybrid",
) -> Dict[str, object]:
    """Compare two chunking configurations side-by-side on the exact same fault log."""
    eng_a = HybridRagEngine(
        kb_dir,
        chunk_size=config_a.get("chunk_size", 25),
        chunk_overlap=config_a.get("chunk_overlap", 0),
    )
    eng_b = HybridRagEngine(
        kb_dir,
        chunk_size=config_b.get("chunk_size", 80),
        chunk_overlap=config_b.get("chunk_overlap", 20),
    )
    hits_a = eng_a.retrieve(query, top_k=config_a.get("top_k", 1), mode=mode)
    hits_b = eng_b.retrieve(query, top_k=config_b.get("top_k", 3), mode=mode)
    return {
        "config_a": {
            **config_a,
            "indexed_chunks": len(eng_a.chunks),
            "top_source": hits_a[0].source if hits_a else None,
            "top_score": hits_a[0].score if hits_a else 0.0,
            "hits": [h.to_dict() for h in hits_a],
        },
        "config_b": {
            **config_b,
            "indexed_chunks": len(eng_b.chunks),
            "top_source": hits_b[0].source if hits_b else None,
            "top_score": hits_b[0].score if hits_b else 0.0,
            "hits": [h.to_dict() for h in hits_b],
        },
    }
