"""Pure-Python Query Rewriter + Cross-Encoder-Style Reranker (v3.0).

Stage 1 (Query Rewriter):
    Expands messy shop-floor shorthand and industrial abbreviations into canonical
    domain terms while preserving original fault codes, robot IDs, and LPNs.

Stage 2 (Cross-Encoder-Style Reranker):
    Rescores top-K Hybrid candidates using joint query-document features:
    - Exact phrase & bigram proximity
    - Severity-weighted fault-code & symptom alignment
    - Section-header & SOP-title matching
    Records exact Rank Before -> Rank After (rank_delta) and score breakdown.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Dict, List, Sequence, Tuple

from rag_engine import FAULT_CODE_TOKEN_RE, RetrievedChunk, tokenize

# Ordered list of (regex, canonical_expansion, category_label)
SHORTHAND_RULES: List[Tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\bt3l2\b", re.IGNORECASE), "Sonic T3L2 AMR", "robot"),
    (re.compile(r"\besd\b", re.IGNORECASE), "electrostatic discharge grounding ESD-BIN-C", "esd"),
    (re.compile(r"\bbit\s*4\b", re.IGNORECASE), "PLC conveyor handshake register TRANSFER_ACK bit 4", "plc"),
    (re.compile(r"\bplc\b", re.IGNORECASE), "PLC conveyor handshake register PLC_READY", "plc"),
    (re.compile(r"\be[- ]?stop\b(?!\s*relays?\b)", re.IGNORECASE), "emergency stop safety reset OSSD LOTO", "safety"),
    (re.compile(r"\bap\s*(?:drop|handover)\b", re.IGNORECASE), "Wi-Fi roaming handover 802.11r RSSI access point drop", "wifi"),
    (re.compile(r"\b(?:wifi|wi-fi)\s*(?:drop|roam|loss)\b", re.IGNORECASE), "Wi-Fi roaming handover 802.11r RSSI", "wifi"),
    (re.compile(r"\bzone\s*stuck\b|\bdeadlock\b|\bzlk\b", re.IGNORECASE), "zone lock deadlock mutex intersection", "zone_lock"),
    (re.compile(r"\b(?:tugger|roller\s*jam|lift\s*stuck)\b", re.IGNORECASE), "tugger roller top-module lift deck HITCH_PIN_LOCKED", "top_module"),
    (re.compile(r"\b(?:andon|alarm\s*flood|tier\s*2)\b", re.IGNORECASE), "ISA-18.2 Andon alarm escalation", "andon"),
    (re.compile(r"\bshift\s*(?:audit|handover)\b", re.IGNORECASE), "shift handover audit open SEV tickets", "shift_audit"),
    (re.compile(r"\b(?:cov|amcl|lidar\s*drift)\b", re.IGNORECASE), "AMCL LiDAR localization covariance fiducial", "navigation"),
    (re.compile(r"\b(?:soc|bms|chg)\b", re.IGNORECASE), "battery SoC BMS charging policy dock", "battery"),
    (re.compile(r"\b(?:wms|ghost\s*load|orphan(?:ed)?\s*load|lpn\s*(?:mismatch|dup|duplicate|orphan))\b", re.IGNORECASE), "WMS reconciliation LPN ledger binding", "wms"),
    (re.compile(r"\b(?:vda\s*load|load\s*drop|deck\s*occ|deckoccupied)\b", re.IGNORECASE), "VDA 5050 load handoff SCAN_LPN_RFID", "vda5050"),
    (re.compile(r"\bklt\b", re.IGNORECASE), "KLT-4314 tote container ESD material handling", "esd"),
]

# Severity weights for fault-code alignment in cross-encoder reranking.
# On multi-fault logs (e.g. SEV-4 BAT-101 + SEV-2 WMS-309), higher-severity
# fault codes earn stronger alignment so the true primary SOP ranks #1.
CODE_SEVERITY_WEIGHT: Dict[str, float] = {
    # SEV-1 (0.48)
    "PLC-509": 0.48, "NAV-204": 0.48, "BAT-105": 0.48, "BAT-207": 0.48,
    "MAT-601": 0.48, "TOP-808": 0.48, "AND-110": 0.48,
    "SAF-310": 0.48, "SAF-314": 0.48, "SAF-318": 0.48,
    # SEV-2 (0.36)
    "VDA-401": 0.36, "VDA-409": 0.36, "VDA-412": 0.36, "PLC-504": 0.36,
    "NAV-308": 0.36, "WMS-301": 0.36, "WMS-309": 0.36, "MAT-604": 0.36,
    "ZLK-704": 0.36, "ZLK-709": 0.36, "TOP-801": 0.36, "TOP-804": 0.36,
    "WIF-904": 0.36, "WIF-908": 0.36, "AND-114": 0.36, "SHF-210": 0.36,
    # SEV-3 (0.22)
    "PLC-502": 0.22, "NAV-301": 0.22, "BAT-102": 0.22, "BAT-203": 0.22,
    "WMS-304": 0.22, "MAT-608": 0.22, "ZLK-701": 0.22, "AND-118": 0.22,
    "SHF-214": 0.22,
    # SEV-4 (0.10)
    "NAV-201": 0.10, "BAT-101": 0.10, "WIF-901": 0.10, "SHF-218": 0.10,
}

# High-signal domain symptom phrases for cross-encoder phrase/symptom alignment
SYMPTOM_PHRASES: List[Tuple[str, float]] = [
    ("duplicate lpn", 0.26),
    ("interlock", 0.24),
    ("light curtain", 0.24),
    ("emergency stop", 0.24),
    ("ossd", 0.22),
    ("loto", 0.22),
    ("esd-bin-c", 0.24),
    ("electrostatic discharge", 0.22),
    ("non-conductive", 0.20),
    ("transfer_ack", 0.22),
    ("plc_ready", 0.20),
    ("scan_lpn_rfid", 0.22),
    ("clear_load_local", 0.22),
    ("roaming handover", 0.22),
    ("802.11r", 0.22),
    ("zone lock", 0.22),
    ("deadlock", 0.22),
    ("mutex", 0.20),
    ("hitch_pin_locked", 0.22),
    ("lift_up_limit", 0.22),
    ("isa-18.2", 0.22),
    ("alarm flood", 0.22),
    ("shift handover", 0.22),
    ("orphaned physical load", 0.22),
    ("covariance", 0.20),
    ("fiducial", 0.20),
    ("contact misalignment", 0.20),
    ("critical battery", 0.22),
    ("opportunity charge", 0.10),
]


@dataclass
class RewriteExpansion:
    matched: str
    expanded: str
    category: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class QueryRewriteResult:
    original_query: str
    rewritten_query: str
    expansions: List[RewriteExpansion]
    changed: bool
    added_terms: List[str]

    def to_dict(self) -> dict:
        return {
            "original_query": self.original_query,
            "rewritten_query": self.rewritten_query,
            "expansions": [e.to_dict() for e in self.expansions],
            "changed": self.changed,
            "added_terms": self.added_terms,
        }


@dataclass
class RerankedChunk:
    chunk_id: str
    source: str
    heading: str
    text: str
    word_count: int
    score: float
    matched_terms: List[str]
    tfidf_score: float
    bm25_score: float
    code_boost: float
    retriever_mode: str
    hybrid_score: float
    rerank_score: float
    phrase_score: float
    alignment_score: float
    header_score: float
    rank_before: int
    rank_after: int
    rank_delta: int

    def to_dict(self) -> dict:
        return asdict(self)


def rewrite_query(query: str) -> QueryRewriteResult:
    """Expand shop-floor shorthand into canonical industrial terminology."""
    expansions: List[RewriteExpansion] = []
    seen_expansions: set[str] = set()
    added_phrases: List[str] = []

    for pattern, expanded, category in SHORTHAND_RULES:
        m = pattern.search(query)
        if m and expanded not in seen_expansions:
            seen_expansions.add(expanded)
            expansions.append(
                RewriteExpansion(
                    matched=m.group(0),
                    expanded=expanded,
                    category=category,
                )
            )
            added_phrases.append(expanded)

    if added_phrases:
        rewritten = f"{query.strip()} | Expanded: {'; '.join(added_phrases)}"
    else:
        rewritten = query.strip()

    orig_tokens = set(tokenize(query))
    new_tokens = [t for t in tokenize(rewritten) if t not in orig_tokens]
    # Preserve order while deduplicating
    added_terms = list(dict.fromkeys(new_tokens))

    return QueryRewriteResult(
        original_query=query,
        rewritten_query=rewritten,
        expansions=expansions,
        changed=bool(expansions),
        added_terms=added_terms,
    )


def _extract_bigrams(tokens: Sequence[str]) -> set[Tuple[str, str]]:
    if len(tokens) < 2:
        return set()
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


def _phrase_proximity_score(q_tokens: Sequence[str], doc_text_low: str, doc_tokens: Sequence[str]) -> float:
    """Score exact bigram overlap and tight-window co-occurrence of query terms."""
    q_bigrams = _extract_bigrams(q_tokens)
    if not q_bigrams:
        return 0.0
    d_bigrams = _extract_bigrams(doc_tokens)
    overlap = len(q_bigrams & d_bigrams)
    bigram_score = min(0.22, 0.055 * overlap)

    # Tight proximity bonus: distinct query terms appearing within a 6-word window
    q_set = set(q_tokens)
    best_window_hits = 0
    if q_set and doc_tokens:
        window_size = 6
        for i in range(len(doc_tokens)):
            win = set(doc_tokens[i : i + window_size])
            hits = len(q_set & win)
            if hits > best_window_hits:
                best_window_hits = hits
    prox_score = min(0.13, 0.03 * max(0, best_window_hits - 1))
    return round(bigram_score + prox_score, 4)


def _code_symptom_alignment_score(query_low: str, doc_text_low: str) -> float:
    """Score severity-weighted fault-code match and exact industrial symptom phrase overlap."""
    q_codes = {c.upper() for c in FAULT_CODE_TOKEN_RE.findall(query_low)}
    d_codes = {c.upper() for c in FAULT_CODE_TOKEN_RE.findall(doc_text_low)}
    matched_codes = q_codes & d_codes

    code_score = 0.0
    if matched_codes:
        # Use highest-severity matched code as primary signal + small bonus for additional matches
        weights = sorted((CODE_SEVERITY_WEIGHT.get(c, 0.25) for c in matched_codes), reverse=True)
        code_score = weights[0] + min(0.10, 0.05 * (len(weights) - 1))

    symptom_score = 0.0
    for phrase, weight in SYMPTOM_PHRASES:
        if phrase in query_low and phrase in doc_text_low:
            symptom_score += weight
    symptom_score = min(0.32, symptom_score)
    return round(code_score + symptom_score, 4)


def _header_match_score(q_tokens: Sequence[str], heading: str, source: str) -> float:
    """Score overlap between query terms and chunk heading + SOP filename stem."""
    q_set = set(q_tokens)
    if not q_set:
        return 0.0
    stem = source.replace(".md", "").replace("_", " ")
    h_tokens = set(tokenize(f"{heading} {stem}"))
    if not h_tokens:
        return 0.0
    overlap = q_set & h_tokens
    ratio = len(overlap) / max(1, min(len(q_set), len(h_tokens)))
    return round(min(0.25, 0.25 * ratio + 0.03 * min(3, len(overlap))), 4)


def rerank_chunks(
    original_query: str,
    rewritten_query: str,
    candidates: Sequence[RetrievedChunk],
    top_k: int = 3,
) -> List[RerankedChunk]:
    """Cross-encoder-style second-stage reranker over Hybrid retrieval candidates."""
    if not candidates:
        return []

    query_low = f"{original_query} {rewritten_query}".lower()
    q_tokens = tokenize(rewritten_query)
    max_hybrid = max((c.score for c in candidates), default=1.0) or 1.0

    scored: List[Tuple[float, int, RetrievedChunk, float, float, float]] = []
    for idx, ch in enumerate(candidates):
        rank_before = idx + 1
        doc_low = ch.text.lower()
        doc_tokens = tokenize(ch.text)

        norm_hybrid = ch.score / max_hybrid
        phrase_s = _phrase_proximity_score(q_tokens, doc_low, doc_tokens)
        align_s = _code_symptom_alignment_score(query_low, doc_low)
        header_s = _header_match_score(q_tokens, ch.heading, ch.source)

        rerank_s = round((0.45 * norm_hybrid) + phrase_s + align_s + header_s, 4)
        scored.append((rerank_s, rank_before, ch, phrase_s, align_s, header_s))

    scored.sort(key=lambda item: (-item[0], item[1], item[2].chunk_id))

    reranked: List[RerankedChunk] = []
    for new_idx, (rerank_s, rank_before, ch, phrase_s, align_s, header_s) in enumerate(scored[:top_k]):
        rank_after = new_idx + 1
        reranked.append(
            RerankedChunk(
                chunk_id=ch.chunk_id,
                source=ch.source,
                heading=ch.heading,
                text=ch.text,
                word_count=ch.word_count,
                score=rerank_s,
                matched_terms=list(ch.matched_terms),
                tfidf_score=ch.tfidf_score,
                bm25_score=ch.bm25_score,
                code_boost=ch.code_boost,
                retriever_mode="rerank",
                hybrid_score=ch.score,
                rerank_score=rerank_s,
                phrase_score=phrase_s,
                alignment_score=align_s,
                header_score=header_s,
                rank_before=rank_before,
                rank_after=rank_after,
                rank_delta=rank_before - rank_after,
            )
        )
    return reranked
