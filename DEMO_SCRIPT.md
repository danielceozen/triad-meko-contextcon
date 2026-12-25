# ContextCon Demo Video Script (< 4:30)

1. **0:00–0:40 — The Problem:**
   Show how multi-agent coding teams waste tokens and break consistency: each new agent starts blind, repeats the same debugging, and proxies silently strip system/identity prompts.
2. **0:40–1:20 — The Architecture:**
   Show `README.md` Mermaid diagram: **Atom, Evening, Celtic, and Ara** all connected to **one Yugabyte Meko datapack** (`triad-coding-standards`), with automatic secret scrubbing and optional Voicebox MCP voices.
3. **1:20–2:45 — Live Demo (`python triad_demo.py --reset --live-llm --speak`):**
   - **Session 1:** Atom discovers the prompt-stripping proxy bug, records the decision trace & artifact in Meko. Evening pulls only Atom's targeted slice from Meko (highlight token reduction!).
   - **Session 2:** Fresh Celtic session (0 chat history) recalls Atom's verified fix, runs live review with verbatim `role: "system"` pass-through, marks the fix **`verified`** (self-learning loop!).
   - **Governance:** Ara demonstrates automatic secret scrubbing on a fake `sk-TEST...` string.
4. **2:45–3:30 — Audit Receipt & Meko UI:**
   Open generated `artifacts/audit_receipt.md` (and Meko web UI if connected locally/cloud) showing every decision trace, artifact, feedback event, and estimated token savings.
5. **3:30–4:00 — Verification & Wrap:**
   Run `python -m unittest -v` (5/5 passing) and summarize the value: one shared memory, zero repeated prompts, zero leaked secrets, auditable decisions.
