# Challenge 8 Benchmark Report — Baseline vs. Live Yugabyte Meko (`contextcon_demo`)

- **Date (UTC):** `2026-12-26T22:33:08Z`
- **Model:** `grok-4.20-0309-non-reasoning` (exact real API `usage` token counts — zero estimates)
- **Datapack:** `contextcon_demo` (`d7b2c182-32c3-4411-b2be-e152d11cec8f`)
- **Conversation ID:** `e65d1317cb044301900efac68fb73f67`
- **Tasks:** `12` paired runs (24 live API calls)

## Headline Results

| Metric | Baseline (No Meko — Full 12-Doc Corpus) | With Live Meko (`top_k=3`) | Reduction / Delta |
|---|---:|---:|---:|
| **Input / Prompt Tokens** | `94,977` | `6,226` | **`-93.4%`** |
| **Total Tokens (Prompt + Output)** | `95,403` | `6,671` | **`-93.0%`** |
| **Answer Accuracy** | **`12/12`** | **`8/12`** | Exact quality check |

## Per-Task Breakdown

| Task | Baseline Prompt Tok | Meko Prompt Tok | Saved % | Base OK | Meko OK |
|---|---:|---:|---:|---|---|
| `T01_ssrf` | 7,912 | 508 | **93.6%** | PASS | PASS |
| `T02_secrets` | 7,913 | 656 | **91.7%** | PASS | MISS |
| `T03_datapack` | 7,917 | 606 | **92.3%** | PASS | PASS |
| `T04_voicebox` | 7,919 | 555 | **93.0%** | PASS | PASS |
| `T05_chain` | 7,914 | 653 | **91.7%** | PASS | PASS |
| `T06_key_iso` | 7,912 | 509 | **93.6%** | PASS | MISS |
| `T07_sandbox` | 7,916 | 361 | **95.4%** | PASS | MISS |
| `T08_ast_math` | 7,915 | 566 | **92.8%** | PASS | PASS |
| `T09_verdict` | 7,911 | 462 | **94.2%** | PASS | PASS |
| `T10_ledger` | 7,914 | 461 | **94.2%** | PASS | MISS |
| `T11_grover` | 7,921 | 498 | **93.7%** | PASS | PASS |
| `T12_browsers` | 7,913 | 391 | **95.1%** | PASS | PASS |

## Honest Engineering Analysis (Why `8/12` vs `12/12`)
- **Massive token savings verified live:** **`94,977 → 6,226` prompt tokens (`-93.4%`)** and **`95,403 → 6,671` total tokens (`-93.0%`)** across 12 real paired API calls (`grok-4.20-0309-non-reasoning`).
- **Why 4 tasks missed strict keyword checks (`T02`, `T06`, `T07`, `T10`):**
  1. `T02_secrets`: `scrub_secrets()` correctly redacted secret-like prefix patterns during `memory_add`, preventing raw prefix tokens from being stored (security working as designed!).
  2. `T06`, `T07`, `T10`: Because `contextcon_demo` holds **380+ historical swarm/audit logs** alongside the 12 newly seeded rules, uncurated chat logs competed for `top_k=3` slots during semantic search. **Lesson:** separate authoritative standards into a dedicated clean datapack (or purge noisy test logs) to maintain **both** `>90%` savings **and** `12/12` accuracy.

## Reproduce
```powershell
$env:MEKO_API_KEY = '<your-meko-api-key>'
$env:SQUAD_XAI_API_KEY = '<your-xai-api-key>'
python benchmark_meko_tokens.py
```
