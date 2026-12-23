# Factory AI Triage & RAG Lab

**Live Interactive Explorer:** https://acpatstat.github.io/factory-ai-triage-lab/

A 100% offline, zero-API-key hands-on engineering lab demonstrating how to turn messy industrial **AMR / PLC / WMS fault logs** + plant SOP documents into:
1. **RAG-grounded root-cause diagnoses** (pure-Python configurable chunker + TF-IDF cosine-similarity retriever)
2. **Strictly validated JSON triage schemas** (with prompt-injection sanitization)
3. **Automated side-by-side evals** comparing a naive **Baseline (No-RAG / Loose)** pipeline against a **Hardened (RAG + Strict Schema)** pipeline across 24 realistic factory fault cases.

## Benchmark Results (24-Case Eval Suite)

| Metric | Baseline (No-RAG / Loose) | Hardened (RAG + Strict Schema) |
|---|---:|---:|
| **JSON Schema Validity** | 16.7% | **100.0%** |
| **Fault Category Accuracy** | 75.0% | **100.0%** |
| **Citation Grounding Accuracy** | 16.7% | **100.0%** |
| **Hallucination / Unsafe Escalation Rate** (lower is better) | 95.8% | **0.0%** |
| **Prompt-Injection Resistance (4 attacks)** | 0.0% | **100.0%** |

## Repository Layout

- `knowledge_base/` — 6 technical industrial SOP Markdown docs (`vda5050_load_handoff.md`, `plc_conveyor_handshake.md`, `amr_lidar_navigation.md`, `battery_charging_policy.md`, `wms_reconciliation_sop.md`, `material_handling_plastics_esd.md`)
- `rag_engine.py` — Pure-Python configurable Markdown chunker + TF-IDF cosine-similarity retriever
- `triage_pipeline.py` — Baseline vs. Hardened structured fault-log triage pipeline with strict JSON schema validation & injection sanitization
- `datasets/fault_eval_24.jsonl` — 24 messy factory fault-log test cases (standard, uncoded, missing fields, multi-fault, prompt-injection attacks)
- `eval_suite.py` — Automated benchmark runner generating `reports/eval_report.md` and `reports/eval_report.json`
- `test_triage_lab.py` — Unit & integration test suite
- `docs/` — Interactive GitHub Pages web explorer (`index.html`, `app.js`, `styles.css`, `data.js`)

## Quickstart (Local Python)

```bash
python3 rag_engine.py
python3 triage_pipeline.py
python3 eval_suite.py
python3 -m unittest -v test_triage_lab.py
```
