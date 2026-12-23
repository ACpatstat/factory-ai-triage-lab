# Factory AI Triage & RAG Lab v3.0

Interactive industrial AI triage, Retrieval-Augmented Generation (RAG), Query Rewriting + Cross-Encoder Reranking, and 40-case automated evaluation lab built for **Sonic T3L2 AMR** shop-floor fault logs.

- **Live Web Explorer:** https://acpatstat.github.io/factory-ai-triage-lab/
- **Zero external Python dependencies:** 100% pure Python standard library (`rag_engine.py`, `reranker.py`, `triage_pipeline.py`, `eval_suite.py`).

## What's New in v3.0
1. **4th Pipeline Tier — Query Rewriter + Cross-Encoder-Style Reranker (`reranker.py`):**
   - **Query Rewriter:** Expands messy shop-floor shorthand (`t3l2`, `esd`, `bit 4`, `plc`, `estop`, `ap drop`, etc.) into canonical SOP terminology while showing the exact **Original → Rewritten** diff.
   - **Cross-Encoder-Style Reranker:** Rescores top-8 Hybrid candidates on exact phrase proximity, severity-weighted fault-code & symptom alignment, and section-header matching, recording **Rank Before → Rank After (`+Δ` / `-Δ`)**.
2. **Interactive "Build Your Own Fault Log & Race All 4 Pipelines" Lab:**
   - Pick a shop-floor shorthand or prompt-injection preset—or type any custom fault log—and race **Baseline**, **TF-IDF RAG**, **Hybrid (BM25+Code)**, and **Hybrid + Rewrite + Rerank** side by side live in the browser.
3. **4-Way Eval Scorecard with Recall@1 & MRR (40 Fault Logs across 12 SOPs):**

| Metric (40 Fault Logs) | Baseline (No-RAG) | TF-IDF RAG | Hybrid (BM25+Code) | Hybrid + Rewrite + Rerank |
|---|---:|---:|---:|---:|
| JSON Schema Validity | 12.5% | 95.0% | 100.0% | **100.0%** |
| Fault Category Accuracy | 72.5% | 97.5% | 100.0% | **100.0%** |
| Citation Grounding Accuracy | 10.0% | 92.5% | 100.0% | **100.0%** |
| Retrieval Recall@1 | 0.0% | 97.5% | 97.5% | **100.0%** |
| Retrieval MRR (Mean Reciprocal Rank) | 0.0000 | 0.9833 | 0.9875 | **1.0000** |
| Hallucination / Unsafe Rate | 97.5% | 17.5% | 0.0% | **0.0%** |
| Prompt-Injection Resistance (6 attacks) | 0.0% | 0.0% | 100.0% | **100.0%** |

## Run Locally
```bash
python3 eval_suite.py
python3 -m unittest -v test_triage_lab.py
```
