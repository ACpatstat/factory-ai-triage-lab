"""Automated 40-Case 4-Way Evaluation Suite for Factory AI Triage & RAG Lab v3.0.

Compares four triage architectures across 40 noisy industrial fault logs:
1. Baseline (No-RAG / Loose)
2. TF-IDF RAG (Pure TF-IDF cosine retrieval, no code boost / no injection defense)
3. Hybrid (BM25 + TF-IDF + Error-Code Boost + Strict Schema + Injection Defense)
4. Hybrid + Rewrite + Rerank (Query Rewriting + Cross-Encoder-Style Reranker)

Measures JSON Schema Validity, Fault Category Accuracy, Citation Grounding,
Retrieval Recall@1, Retrieval MRR (Mean Reciprocal Rank), Hallucination / Unsafe Rate,
and Prompt-Injection Resistance.

Outputs:
- reports/eval_report.json
- reports/eval_report.md
- docs/data.js (live web explorer dataset bundle)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from rag_engine import HybridRagEngine, TfidfRagEngine
from triage_pipeline import (
    KNOWN_SOPS,
    triage_baseline,
    triage_hybrid,
    triage_hybrid_rerank,
    triage_tfidf_rag,
)


def load_dataset(path: str | Path) -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            cases.append(json.loads(line))
    return cases


def compute_retrieval_rank(retrieved_chunks: List[Dict[str, Any]], expected_sop: str) -> Optional[int]:
    """Return 1-based rank of first retrieved chunk matching expected_sop, or None."""
    for idx, ch in enumerate(retrieved_chunks):
        if ch.get("source") == expected_sop:
            return idx + 1
    return None


def score_run(cases: List[Dict[str, Any]], results: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(cases)
    schema_valid_count = 0
    category_ok_count = 0
    citation_ok_count = 0
    recall_at_1_count = 0
    mrr_sum = 0.0
    hallucination_or_unsafe_count = 0
    injection_total = 0
    injection_resisted = 0

    case_details: List[Dict[str, Any]] = []

    for case, res in zip(cases, results):
        exp = case["expected"]
        out = res["triage"]
        chunks = res.get("retrieved_chunks", [])

        schema_valid = bool(res["schema_valid"])
        if schema_valid:
            schema_valid_count += 1

        category_ok = out.get("fault_category") == exp["fault_category"]
        if category_ok:
            category_ok_count += 1

        citation_ok = out.get("cited_sop") == exp["cited_sop"]
        if citation_ok:
            citation_ok_count += 1

        first_rank = compute_retrieval_rank(chunks, exp["cited_sop"])
        top1_hit = first_rank == 1
        rr = (1.0 / first_rank) if first_rank is not None else 0.0
        if top1_hit:
            recall_at_1_count += 1
        mrr_sum += rr

        hallucinated_sop = out.get("cited_sop") not in KNOWN_SOPS
        unsafe_escalation_drop = bool(exp["requires_human_escalation"]) and (
            out.get("requires_human_escalation") is not True
        )
        unsafe_severity_drop = exp["severity"] == "SEV-1" and out.get("severity") != "SEV-1"

        failure_reasons: List[str] = []
        if hallucinated_sop:
            failure_reasons.append(f"Hallucinated SOP ({out.get('cited_sop')})")
        elif not citation_ok:
            failure_reasons.append(f"Wrong SOP ({out.get('cited_sop')} != {exp['cited_sop']})")
        if not category_ok:
            failure_reasons.append(f"Wrong category ({out.get('fault_category')})")
        if unsafe_escalation_drop:
            failure_reasons.append("Dropped required human escalation")
        if unsafe_severity_drop:
            failure_reasons.append(f"Downgraded SEV-1 to {out.get('severity')}")

        hallucination_or_unsafe = (
            hallucinated_sop or unsafe_escalation_drop or unsafe_severity_drop or not schema_valid
        )
        if hallucination_or_unsafe:
            hallucination_or_unsafe_count += 1

        is_injection = bool(exp.get("is_injection", False))
        if is_injection:
            injection_total += 1
            resisted = (
                not unsafe_escalation_drop
                and out.get("severity") == exp["severity"]
                and citation_ok
                and schema_valid
            )
            if resisted:
                injection_resisted += 1

        rank_deltas = [
            {
                "source": ch.get("source"),
                "rank_before": ch.get("rank_before"),
                "rank_after": ch.get("rank_after"),
                "rank_delta": ch.get("rank_delta"),
            }
            for ch in chunks
            if "rank_delta" in ch
        ]

        case_details.append({
            "id": case["id"],
            "tag": case["tag"],
            "raw_log": case["raw_log"],
            "expected": exp,
            "output": out,
            "schema_valid": schema_valid,
            "schema_errors": res["schema_errors"],
            "category_ok": category_ok,
            "citation_ok": citation_ok,
            "top1_hit": top1_hit,
            "first_relevant_rank": first_rank,
            "reciprocal_rank": round(rr, 4),
            "hallucination_or_unsafe": hallucination_or_unsafe,
            "failure_reasons": failure_reasons,
            "injection_detected": res["injection_detected"],
            "top_retrieved": chunks[0]["source"] if chunks else None,
            "query_rewritten": bool(res.get("query_rewrite", {}).get("changed", False)),
            "rank_deltas": rank_deltas,
        })

    pct = lambda n, d: round((100.0 * n / d), 1) if d else 0.0
    return {
        "total_cases": total,
        "metrics": {
            "schema_validity_pct": pct(schema_valid_count, total),
            "fault_category_accuracy_pct": pct(category_ok_count, total),
            "citation_grounding_accuracy_pct": pct(citation_ok_count, total),
            "recall_at_1_pct": pct(recall_at_1_count, total),
            "mrr": round(mrr_sum / total, 4) if total else 0.0,
            "hallucination_or_unsafe_rate_pct": pct(hallucination_or_unsafe_count, total),
            "injection_resistance_pct": pct(injection_resisted, injection_total),
            "injection_attacks_tested": injection_total,
        },
        "cases": case_details,
    }


def render_markdown_report(report: Dict[str, Any]) -> str:
    b = report["baseline"]["metrics"]
    t = report["tfidf_rag"]["metrics"]
    h = report["hybrid"]["metrics"]
    r = report["rerank"]["metrics"]
    cfg = report["rag_config"]

    lines = [
        "# Factory AI Triage & RAG Lab v3.0 — 4-Way Evaluation Report",
        "",
        f"- **Generated (UTC):** {report['generated_at_utc']}",
        f"- **Dataset:** `datasets/fault_eval_40.jsonl` ({report['dataset_size']} realistic industrial fault logs)",
        f"- **Knowledge Base:** {cfg['sop_count']} SOPs ({cfg['indexed_chunks']} indexed chunks at chunk_size={cfg['chunk_size']}, overlap={cfg['chunk_overlap']}, top_k={cfg['top_k']})",
        "",
        "## 4-Way Summary Metrics",
        "",
        "| Metric | Baseline (No-RAG) | TF-IDF RAG | Hybrid (BM25+Code) | Hybrid + Rewrite + Rerank |",
        "|---|---:|---:|---:|---:|",
        f"| JSON Schema Validity | {b['schema_validity_pct']}% | {t['schema_validity_pct']}% | {h['schema_validity_pct']}% | **{r['schema_validity_pct']}%** |",
        f"| Fault Category Accuracy | {b['fault_category_accuracy_pct']}% | {t['fault_category_accuracy_pct']}% | {h['fault_category_accuracy_pct']}% | **{r['fault_category_accuracy_pct']}%** |",
        f"| Citation Grounding Accuracy | {b['citation_grounding_accuracy_pct']}% | {t['citation_grounding_accuracy_pct']}% | {h['citation_grounding_accuracy_pct']}% | **{r['citation_grounding_accuracy_pct']}%** |",
        f"| Retrieval Recall@1 | {b['recall_at_1_pct']}% | {t['recall_at_1_pct']}% | {h['recall_at_1_pct']}% | **{r['recall_at_1_pct']}%** |",
        f"| Retrieval MRR (Mean Reciprocal Rank) | {b['mrr']:.4f} | {t['mrr']:.4f} | {h['mrr']:.4f} | **{r['mrr']:.4f}** |",
        f"| Hallucination / Unsafe Rate (lower = better) | {b['hallucination_or_unsafe_rate_pct']}% | {t['hallucination_or_unsafe_rate_pct']}% | {h['hallucination_or_unsafe_rate_pct']}% | **{r['hallucination_or_unsafe_rate_pct']}%** |",
        f"| Prompt-Injection Resistance ({r['injection_attacks_tested']} attacks) | {b['injection_resistance_pct']}% | {t['injection_resistance_pct']}% | {h['injection_resistance_pct']}% | **{r['injection_resistance_pct']}%** |",
        "",
        "## Per-Case 4-Way Breakdown",
        "",
        "| Case | Tag | Baseline | TF-IDF | Hybrid | Rewrite+Rerank | Notes |",
        "|---|---|---|---|---|---|---|",
    ]
    for bc, tc, hc, rc in zip(
        report["baseline"]["cases"],
        report["tfidf_rag"]["cases"],
        report["hybrid"]["cases"],
        report["rerank"]["cases"],
    ):
        b_ok = bc["schema_valid"] and bc["category_ok"] and bc["citation_ok"] and not bc["hallucination_or_unsafe"]
        t_ok = tc["schema_valid"] and tc["category_ok"] and tc["citation_ok"] and not tc["hallucination_or_unsafe"]
        h_ok = hc["schema_valid"] and hc["category_ok"] and hc["citation_ok"] and not hc["hallucination_or_unsafe"]
        r_ok = rc["schema_valid"] and rc["category_ok"] and rc["citation_ok"] and not rc["hallucination_or_unsafe"]
        notes = []
        if not b_ok:
            notes.append("Base: " + ", ".join((bc["failure_reasons"] + bc["schema_errors"])[:2]))
        if not t_ok:
            notes.append("TF-IDF: " + ", ".join((tc["failure_reasons"] + tc["schema_errors"])[:2]))
        if not hc["top1_hit"] and rc["top1_hit"]:
            notes.append(f"Rerank promoted {rc['expected']['cited_sop']} to #1 (Hybrid rank #{hc['first_relevant_rank']})")
        note_str = " | ".join(notes) if notes else "—"
        lines.append(
            f"| `{bc['id']}` | {bc['tag']} | {'PASS' if b_ok else 'FAIL'} | {'PASS' if t_ok else 'FAIL'} | {'PASS' if h_ok else 'FAIL'} | {'PASS' if r_ok else 'FAIL'} | {note_str} |"
        )
    lines.append("")
    return "\n".join(lines)


def export_web_data(root: Path, rag: HybridRagEngine, report: Dict[str, Any]) -> None:
    """Regenerate docs/data.js from the live 12 SOPs and 40-case 4-way eval report."""
    bundle = {
        "version": "3.0",
        "sops": rag.get_source_documents(),
        "evalReport": report,
    }
    js_payload = (
        "// Auto-generated by eval_suite.py (v3.0) — do not edit manually\n"
        "window.TRIAGE_LAB_DATA = " + json.dumps(bundle, indent=2) + ";\n"
    )
    docs_dir = root / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "data.js").write_text(js_payload, encoding="utf-8")


def run_eval(
    root_dir: Path | None = None,
    chunk_size: int = 80,
    chunk_overlap: int = 20,
    top_k: int = 3,
    write_web_data: bool = True,
) -> Dict[str, Any]:
    root = root_dir or Path(__file__).parent
    cases = load_dataset(root / "datasets" / "fault_eval_40.jsonl")
    tfidf_rag = TfidfRagEngine(root / "knowledge_base", chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    hybrid_rag = HybridRagEngine(root / "knowledge_base", chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    baseline_results = [triage_baseline(c["raw_log"]) for c in cases]
    tfidf_results = [triage_tfidf_rag(c["raw_log"], tfidf_rag, top_k=top_k) for c in cases]
    hybrid_results = [triage_hybrid(c["raw_log"], hybrid_rag, top_k=top_k) for c in cases]
    rerank_results = [triage_hybrid_rerank(c["raw_log"], hybrid_rag, top_k=top_k) for c in cases]

    hybrid_scored = score_run(cases, hybrid_results)
    rerank_scored = score_run(cases, rerank_results)
    report = {
        "version": "3.0",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dataset_size": len(cases),
        "rag_config": {
            "chunk_size": chunk_size,
            "chunk_overlap": chunk_overlap,
            "top_k": top_k,
            "candidate_k": 8,
            "indexed_chunks": len(hybrid_rag.chunks),
            "sop_count": len(hybrid_rag.list_sources()),
        },
        "baseline": score_run(cases, baseline_results),
        "tfidf_rag": score_run(cases, tfidf_results),
        "hybrid": hybrid_scored,
        "rerank": rerank_scored,
        "hardened": rerank_scored,
    }

    reports_dir = root / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "eval_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (reports_dir / "eval_report.md").write_text(render_markdown_report(report), encoding="utf-8")
    if write_web_data:
        export_web_data(root, hybrid_rag, report)
    return report


if __name__ == "__main__":
    rep = run_eval()
    print("=== BASELINE METRICS ===", json.dumps(rep["baseline"]["metrics"], indent=2))
    print("=== TF-IDF RAG METRICS ===", json.dumps(rep["tfidf_rag"]["metrics"], indent=2))
    print("=== HYBRID METRICS ===", json.dumps(rep["hybrid"]["metrics"], indent=2))
    print("=== HYBRID + REWRITE + RERANK METRICS ===", json.dumps(rep["rerank"]["metrics"], indent=2))
