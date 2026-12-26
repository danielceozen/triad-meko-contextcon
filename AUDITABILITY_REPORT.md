# Challenge 7 Auditability Report — "Show Your Work" (`Triad Studio v3.3`)

> A non-engineer judge can inspect **every decision, every memory hop, every sandbox exit code, and every tamper-proof receipt** from a real live Triad run in under **2 minutes**.

## 1. Real Live End-to-End Trace (`contextcon_demo`)
- **Yugabyte Meko Datapack:** `contextcon_demo` (`d7b2c182-32c3-4411-b2be-e152d11cec8f`)
- **Live v3.3 Milestone Run (`APPROVED`, `10.94s`):**
  - **Conversation ID:** `cec09a25a8714bfd9610ba994bb02dc4`
  - **Audit Artifact:** `Swarm_Audit_1798322839.md`
  - **Leo Sandbox (`542ms`):** `exit_code=0` — `V33_LIVE_OK math=71 grover_10q_prob=0.999461 calls=25vs512`
  - **Evening → Atom:** `PASS` (`xai:grok-4.20-0309-non-reasoning`, `2,248ms`)
  - **Ara → Evening:** `PASS` (`xai:grok-4.20-0309-non-reasoning`, `1,186ms`)
  - **Celtic → Leo:** `PASS` (`grok-4.3`, `5,646ms`)
  - **Ara → Celtic:** `PASS` (`xai:grok-4.20-0309-non-reasoning`, `1,350ms`)
- **Live Stage 2 Verification Run (`APPROVED`, `10.39s`):**
  - **Audit Artifact:** `Swarm_Audit_1798322949.md`
  - **Leo Sandbox (`1,008ms`):** `exit_code=0` — `STAGE2_OK grover_14q=100/8192 prob=1.0 ledger_tamper_caught=True`
- **Artifact Round-Trip Proof (`artifact_put` → `artifact_get`):**
  - **Artifact ID:** `f8f1d7c3-6f1e-4e1d-807c-3a34ba4dcc39` (`Triad_v3_3_RoundTrip.md`, `147` bytes, `stored_in: db`)
  - **SHA-256 `content_hash`:** `cd53ea2aa76c0207e8626f123179284401841a02092640447e84d1618bfdb302`

## 2. How Every Decision Is Reconstructed (Zero Black Boxes)
1. **Before planning:** Atom & Leo query live Meko excluding the current `conversation_id`, so recalled rules genuinely come from prior sessions.
2. **Every hop writes a separate Meko record:** All 6 hops (`Atom Plan`, `Evening→Atom`, `Ara→Evening`, `Leo Sandbox/Verify`, `Celtic→Leo`, `Ara→Celtic`) record their own `memory_id`, model name, duration (`ms`), status (`PASS`/`HOLD`), and concise rationale.
3. **Markdown-safe HOLD enforcement:** `smart_router_guard.py` strips Markdown (`**HOLD**`, `_HOLD_`, `### HOLD`) and detects unclosed code fences so no negative review can ever slip through as `PASS`.
4. **Track B overrides fake optimism:** If Leo's isolated sandbox returns `exit_code != 0`, Ara holds the run **even if** a reviewer wrote `"PASS"`.
5. **Immutable local mutation ledger (`forge_gate.py`):** Proposed edits write SHA-256 hash-chained, HMAC-signed JSONL entries (`prev_hash` → `entry_hash` → `owner_sig`). Modifying **1 byte** of any prior entry fails `verify_chain()` immediately (`hash_mismatch_at_line_1`).

## 3. Verified Live Defense Proofs (Not Rubber-Stamped)
- **Fake secret injection gauntlet (`leaked=False`):** Synthetic `gsk_`, `xai-`, `mko_tkn_`, and `mongodb://` strings were redacted before hitting Meko storage.
- **SSRF / `file://` attack gauntlet:** `127.0.0.1:8088`, `169.254.169.254`, and `file:///C:/Windows/win.ini` were blocked (`HOLD`).
- **Self-healing failure → fix loop:** Broken `divide_safe` (`exit_code=1`) triggered **`HOLD`** with Ara advisor coaching; fixed `divide_safe` (`exit_code=0`) triggered **`APPROVED`**.
- **Ledger tamper test:** Altering `"TEST"` → `"HACK"` inside line 1 triggered `ledger_tamper_caught=True`.

## 4. Reproduce in One Command
```powershell
python -m unittest discover -s tests -v   # 20/20 unit tests PASS (no API keys needed)
```
