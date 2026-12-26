# Triad Studio v3.3 — One Memory, Every Coding Agent

> Built for **ContextCon: Remember Everything** (YugabyteDB / HackerEarth) — Track: **Challenge 1: One Memory, Every Coding Agent**  
> Created by **Daniel Geary, CCHt** — Founder, **Zen Hypnosis** (501(c)(3) Nonprofit, Attalla, Alabama)

Five specialized, voice-cloned AI agents (**Atom**, **Evening**, **Ara**, **LeoMindbender**, and **Celtic**) coordinate inside an Antigravity-style Electron desktop studio over **one persistent Yugabyte Meko context layer** (`contextcon_demo`) — combining **`49` live Yugabyte Meko MCP tools + `42` Twins tool modules (`91` tools total) + `11` skills**.

## Architecture & Exact 2-Lane Review Chain

```text
Track A (Planning & Code):      Atom plans  ──►  Evening checks Atom  ──►  Ara checks Evening
Track B (Execution & Review):   Leo sandbox ──►  Celtic checks Leo    ──►  Ara checks Celtic
Supervisor & Final Gatekeeper:  Ara reconciles BOTH lanes — cheers clean wins, coaches HOLDs
```

| Agent | Role | Model Routing | Voice Clone |
|---|---|---|---|
| **Atom** | Co-Lead · Reasoning & Planning | `SQUAD_XAI_API_KEY` (`grok-4.20-0309-non-reasoning`) + 2 Groq failover keys | Exact 30.000s Voicebox clone |
| **Evening** | Co-Lead · Code, Logic & Everyday Chat | `SQUAD_XAI_API_KEY` (`grok-4.20-0309-non-reasoning`) + 2 Groq failover keys | Exact 30.000s Voicebox clone |
| **Ara** | Supervisor, Mentor, Advisor & Final Gatekeeper | `SQUAD_XAI_API_KEY` (`grok-4.20-0309-non-reasoning`) + 2 Groq failover keys | Exact 30.000s Voicebox clone |
| **LeoMindbender** | Execution · Isolated Python Sandbox | `SQUAD_XAI_API_KEY` (`grok-4.20-0309-non-reasoning`) + 2 Groq failover keys | Exact 30.000s Voicebox clone |
| **Celtic** | Direct Review · Verbatim `pass_through` | Dedicated `XAI_API_KEY` (`grok-4.3`, `config/identity_prompt.txt` verbatim) | Exact 30.000s Voicebox clone |

## Key Capabilities
- **Live Yugabyte Meko MCP (`https://mcp.mekodata.ai/mcp`):** Targets `contextcon_demo` (never silently falls back to `meko_default_datapack`), traces every hop with real `memory_id`s, exports `Swarm_Audit_*.md` + `audit_receipt.md/.json`, excludes the current conversation from cross-session recall so fresh sessions actually pull prior rules, and exposes all **49 live Meko tools** in the workbench UI.
- **No Rubber-Stamping / Strict Gatekeeper:** Markdown-safe HOLD parser (`**HOLD**`, `_HOLD_`, `### HOLD`), honest error reporting when an LLM is unavailable, and real isolated Python sandbox checks (`exit_code != 0` automatically triggers `HOLD` across Celtic and Ara).
- **Hands-Free Voice & Managed Voicebox (MIT License):** Spawns headless `voicebox-server-cuda.exe --parent-pid <PID>` inside Triad Studio with 5 exact `30.000s` (24kHz mono PCM) clones, automatic WAV caching (`artifacts/voice_cache/`), and WebAudio 16kHz PCM VAD + local Whisper transcription.
- **Docked Chromium Side Browser + Automation:** Electron `WebContentsView` side browser plus real **Playwright (`1.66.1`)** and **Selenium (`4.55.0`)** with SSRF/scheme/path-traversal guards (`browser_engine.py`).
- **v3.3 Hardening & Invention Pipeline:**
  - **`smart_router_guard.py`** — Pure-AST math verifier (zero `eval`/`compile`/`exec`), thread-safe Groq `429` token bucket, Markdown/fence-safe verdict parser, strict Track B `exit_code == 0` gate, and complexity-scored escalation (`llama3.2:1b` → Groq → `grok-4.20` → `grok-4.7`).
  - **`forge_gate.py`** — Zero-trust DryRun Arena (isolated temp replica + scrubbed env), OWASP/slopsquatting scanner (`sys.stdlib_module_names`), `OwnerGate`, and tamper-evident SHA-256 hash-chained `ForgeLedger`.
  - **`code_invention_runner.py`** — Blueprint → live Atom code → `forge_gate` verification → signed ledger receipt.
  - **`security_guards.py`** — Verified stdlib-only XSS, parameterized SQLite SQLi, SSRF (incl. trailing-dot `169.254.169.254.`), and slopsquatting guards.
  - **Quantum Simulator (`sandbox_runner.py`):** Exact 2-qubit Bell state **plus** vectorized `2–16` qubit **Grover's Search** (`POST /api/sandbox/quantum` with `mode: "grover"`).

## Why It Stands Out (ContextCon Rubric)
| Criterion | How Triad Studio Delivers |
|---|---|
| **Use of Meko (30%)** | Shared `contextcon_demo` datapack across 5 agents, 49 live MCP tools wired in UI, cross-session recall excluding current conversation, `memory_promote` self-learning loop, and traceable `Swarm_Audit_*.md` artifacts. |
| **Impact & Usefulness (25%)** | Codifies project rules once, stops multi-agent teams from drifting or leaking secrets into memory, and distinguishes casual chat from engineering runs. |
| **Technical Execution (20%)** | Clean Python core, **20 automated unit tests**, fail-loudly Meko client, pure-AST verifier, `forge_gate` dry-run ledger, scrubbed-env sandbox, verbatim `role: "system"` pass-through, Playwright + Selenium automation. |
| **Innovation (15%)** | 2-lane parallel peer-review hierarchy with Ara as supervisor/mentor/advisor/gatekeeper, secret scrubbing, live browser automation, and hands-free cloned voices. |
| **Presentation (10%)** | Live desktop studio, unlisted demo video (`https://youtu.be/SGY3YiU-7rA`), 6-slide presentation deck, and traceable audit receipts. |

## Before vs. After (Measured Live — `BENCHMARK_REPORT.md` & `AUDITABILITY_REPORT.md`)
| Metric | Baseline (No Meko / Full Corpus) | Triad Studio v3.3 + Live Meko | Delta |
|---|---:|---:|---:|
| **Input / Prompt Tokens (12 paired tasks)** | `94,977` | **`6,226`** | **`-93.4%`** |
| **Total Tokens (Prompt + Output)** | `95,403` | **`6,671`** | **`-93.0%`** |
| **Answer Accuracy (noisy 380+ log pack)** | `12 / 12` | `8 / 12` *(see `BENCHMARK_REPORT.md`)* | Curated pack recommended |
| **Secret Leaks to Shared Memory** | Unscrubbed | **`0` (`leaked=False`)** | Redacted pre-write |
| **Unapproved / Broken-Build Passes** | Rubber-stamped | **`0` (`HOLD` on `exit_code != 0` & `**HOLD**`)** | Hard gate enforced |
| **Audit Traceability** | Black-box chat | **6 hop `memory_id`s + `Swarm_Audit_*.md` + SHA-256 ledger** | `<2 min` judge review |

## Quickstart

```powershell
# 1. Run all 20 automated unit tests (zero API keys needed)
python -m unittest discover -s tests -v

# 2. Launch Triad Studio desktop app (starts app.py + managed Voicebox if localhost)
.\LAUNCH_DESKTOP.bat

# 3. Required env vars for live multi-agent + Meko runs
$env:MEKO_MCP_URL = "https://mcp.mekodata.ai/mcp"
$env:MEKO_API_KEY = "<your-meko-api-key>"
$env:XAI_API_KEY       = "<your-xai-api-key>"         # Celtic only (verbatim pass_through)
$env:SQUAD_XAI_API_KEY = "<optional-squad-xai-key>"   # Optional fast primary (grok-4.20-0309-non-reasoning) for Atom/Evening/Ara/Leo
# Plus per-agent Groq failover keys: ATOM_GROQ_KEY_1/2, EVENING_GROQ_KEY_1/2, ARA_GROQ_KEY_1/2, LEO_GROQ_KEY_1/2
```

## Security & Synthetic Data
- Zero hardcoded API keys, tokens, passwords, or database URIs.
- Built-in `scrub_secrets()` redacts `mko_tkn_`, `xai-`, `gsk_`, `sk-`, and DB URIs before saving or speaking context.
- Isolated sandbox runs Python in a temp directory with only safe OS environment variables (no API keys or DB URIs leaked).
- Uses **synthetic data only** for all ContextCon demos and tests.

## License
MIT — see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
