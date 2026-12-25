# Triad + Meko — One Memory, Every Coding Agent

> Built for **ContextCon: Remember Everything** (YugabyteDB / HackerEarth) — Track: **One Memory, Every Coding Agent**

Four specialized coding agents (**Atom**, **Evening**, **Ara**, and **Celtic**) share **one persistent Yugabyte Meko context layer** (`triad-coding-standards`). Fixes, standards, artifacts, and decision traces survive across sessions and across agents — eliminating repeated prompts, cutting token waste, and stopping proxies from stripping agent identity prompts.

## Architecture

```mermaid
flowchart LR
    A["Atom (Lead Engineer)"] --> M["Yugabyte Meko Context Layer (MCP)"]
    E["Evening (Strategy & QA)"] --> M
    C["Celtic (Grok 3 Mini Verbatim Review)"] --> M
    R["Ara (Governance & Docs)"] --> M
    M --> S["Secret Scrubber + Self-Learning Feedback Loop"]
    M --> D["Audit Receipt (.md & .json)"]
    C --> P["Direct OpenAI-Compatible API / Local llama.cpp --jinja"]
    A -. optional .-> V["Local Voicebox MCP (:17493)"]
    E -. optional .-> V
    R -. optional .-> V
```

## Why It Stands Out (ContextCon Rubric)
| Criterion | How Triad + Meko Delivers |
|---|---|
| **Use of Meko (30%)** | Shared datapack for memories, persistent artifacts, decision tracing, AND a self-learning verification/supersede feedback loop (`meko_context.py`). |
| **Impact & Usefulness (25%)** | Stops multi-agent teams from re-debugging the same issues or leaking secrets into shared memory. |
| **Technical Execution (20%)** | Zero-dependency Python stdlib core, portable relative configs, automated `unittest` suite, exportable audit receipts, verbatim `role: "system"` pass-through. |
| **Innovation (15%)** | Combines shared Meko memory + automatic secret scrubbing + live token-reduction telemetry + optional cloned-voice output via Jamie Pine's local Voicebox. |
| **Presentation (10%)** | One-command 2-session demo (`triad_demo.py`), generated `artifacts/audit_receipt.md`, and included `< 5 min` video script (`DEMO_SCRIPT.md`). |

## Quickstart

```powershell
# 1. Run automated test suite (zero API keys needed)
python -m unittest -v

# 2. Run the 2-session demo in offline preview mode (zero API keys needed)
python triad_demo.py --reset

# 3. Connect live Yugabyte Meko MCP
$env:MEKO_MCP_URL = "https://mcp.mekodata.ai/mcp"   # or http://127.0.0.1:7777/mcp (WSL2/Linux/macOS)
$env:MEKO_API_KEY = "<your-meko-api-key>"
python triad_demo.py

# 4. Optional: live Celtic review (verbatim system prompt, zero proxy stripping)
$env:XAI_API_KEY = "<your-xai-api-key>"
python triad_demo.py --live-llm

# 5. Optional: speak agent turns aloud through local Voicebox (:17493)
python triad_demo.py --speak
```

## Security & Synthetic Data
- Zero hardcoded API keys, passwords, tokens, or personal paths.
- Built-in `scrub_secrets()` redacts common key patterns and DB URIs before any context is saved or transmitted.
- Uses **synthetic data only** for all demonstrations and tests.

## License
MIT — see [LICENSE](LICENSE).
