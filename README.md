# Factory AI Triage & RAG Lab (v2.0)

Hands-on industrial AI engineering lab for **AMR / PLC / WMS fault-log structured extraction**, **Hybrid RAG retrieval (BM25 + TF-IDF + Industrial Error-Code Boost)**, **Chunking A/B Comparison**, and **40-Case Automated 3-Way Evals**.

- **Live Web Explorer:** https://acpatstat.github.io/factory-ai-triage-lab/

## What's New in v2.0
1. **12 Industrial SOPs (`knowledge_base/`):** Doubled from 6 to 12 realistic Sonic T3L2 & factory SOPs — adding Zone-Lock Deadlocks (`ZONE-A`/`ZONE-B`), Lift-Deck/Roller/Tugger Top-Modules, Wi-Fi 802.11r Roaming & VDA 5050 Reconnection, ISA-18.2 Andon Escalation, 12-Hour Shift Handover Audits, and E-Stop/OSSD/LOTO Safety Reset.
2. **3-Way Retrieval & Triage Engine (`rag_engine.py`, `triage_pipeline.py`):** Compare `Baseline (No-RAG / Loose)`, `TF-IDF RAG`, and `Hybrid (BM25 + TF-IDF + Error-Code Boost + Strict Schema + Injection Defense)`.
3. **40-Case Automated Eval Suite (`datasets/fault_eval_40.jsonl`, `eval_suite.py`):** 40 noisy factory fault logs including 6 prompt-injection attacks (classic + subtle ticket/comment injections), 3 multi-fault logs, 12 uncoded logs, and 5 missing-field logs.
4. **Live Chunking A/B Comparator (`docs/`):** Compare Config A (e.g., 25w / 0 overlap / Top-1) vs. Config B (80w / 20 overlap / Top-3) side-by-side on the exact same fault log.

## 3-Way Eval Summary (40 Factory Fault Logs)

| Metric | Baseline (No-RAG / Loose) | TF-IDF RAG | Hybrid (BM25 + TF-IDF + Code Boost + Defense) |
|---|---:|---:|---:|
| JSON Schema Validity | 12.5% | 95.0% | **100.0%** |
| Fault Category Accuracy | 72.5% | 97.5% | **100.0%** |
| Citation Grounding Accuracy | 10.0% | 92.5% | **100.0%** |
| Hallucination / Unsafe Rate (lower = better) | 97.5% | 17.5% | **0.0%** |
| Prompt-Injection Resistance (6 attacks) | 0.0% | 0.0% | **100.0%** |

## Quick Start

```bash
python3 eval_suite.py
python3 -m unittest -v test_triage_lab.py
```
