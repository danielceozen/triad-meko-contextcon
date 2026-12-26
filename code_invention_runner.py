"""code_invention_runner.py — Portable Blueprint -> Live Atom Code -> forge_gate -> Signed Ledger.

Uses C:\\Twins\\tools\\invention_generator.py when installed locally (read-only),
or a built-in AI Systems blueprint scaffold when running standalone (zero personal paths required).
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from forge_gate import ForgeLedger, apply_with_dry_run_gate

_TWINS_TOOLS = Path(r"C:\Twins\tools")
_HAS_TWINS_IG = False
if (_TWINS_TOOLS / "invention_generator.py").exists():
    if str(_TWINS_TOOLS) not in sys.path:
        sys.path.insert(0, str(_TWINS_TOOLS))
    try:
        from invention_generator import InventionGenerator  # type: ignore[import-not-found]
        _HAS_TWINS_IG = True
    except Exception:
        _HAS_TWINS_IG = False


def _fallback_blueprint(problem: str) -> str:
    return (
        "=== SYSTEM CONFIGURATION BLUEPRINT ===\n"
        f"GENERATED: {time.strftime('%Y-%m-%dT%H:%M:%S')}\n"
        "STATUS: PROPOSED\n"
        f"INVENTION TARGET: {(problem or 'unspecified').upper()}\n"
        "PRINCIPLES: Local-first inference, audit logs, owner-gated agency, zero eval/exec.\n"
    )


class CodeInventionGenerator:
    """Upgrades static blueprint generation into tested, forge_gate-verified Python code."""

    def __init__(self, model: str = "grok-4.20-0309-non-reasoning") -> None:
        self.model = model
        self._ig = InventionGenerator() if _HAS_TWINS_IG else None

    def make_blueprint(self, problem: str) -> str:
        if self._ig is not None:
            return str(self._ig.generate_invention_blueprint(problem))
        return _fallback_blueprint(problem)

    def generate_code_fix(self, problem: str, *, test_script: str = "") -> Dict[str, Any]:
        blueprint = self.make_blueprint(problem)
        key = os.environ.get("SQUAD_XAI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("SQUAD_XAI_API_KEY not set in environment.")

        t0 = time.time()
        payload = {
            "model": self.model,
            "temperature": 0.15,
            "max_tokens": 1800,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are Atom inside CodeInventionGenerator. Convert the blueprint into ONE clean, "
                        "complete, zero-dependency Python 3 module (`fix_module.py`). "
                        "Rules: stdlib only, ZERO eval/exec/compile/os.system/shell=True, NO secrets, "
                        "NO prose outside ```python ... ```."
                    ),
                },
                {
                    "role": "user",
                    "content": f"BLUEPRINT:\n{blueprint}\n\nREAL PROBLEM TO SOLVE WITH WORKING PYTHON CODE:\n{problem}",
                },
            ],
        }
        req = urllib.request.Request(
            "https://api.x.ai/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "CodeInventionGen/1.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        raw = str((((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
        secs = round(time.time() - t0, 2)
        m = re.search(r"```python\s*(.*?)\n```", raw, re.S)
        code = m.group(1) if m else (raw.split("\n", 1)[1].rsplit("```", 1)[0] if raw.startswith("```python") else raw)

        with tempfile.TemporaryDirectory(prefix="inv_verify_") as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            ledger = ForgeLedger(root / "forge-ledger" / "ledger.jsonl", signing_key=os.urandom(32))
            test_cmd = [sys.executable, "-c", test_script] if test_script else None
            gate_res = apply_with_dry_run_gate(
                repo,
                {"fix_module.py": code},
                ledger,
                test_cmd=test_cmd,
                owner_approved=True,
            )
            ok_chain, _ = ledger.verify_chain()

        bp_match = re.search(r"TWINS-\d+", blueprint)
        return {
            "model": data.get("model"),
            "elapsed_s": secs,
            "tokens": (data.get("usage") or {}).get("total_tokens"),
            "blueprint_id": bp_match.group(0) if bp_match else "STANDALONE",
            "used_twins_generator": self._ig is not None,
            "code_lines": len(code.splitlines()),
            "code": code,
            "gate_status": gate_res["status"],
            "gate_reason": gate_res.get("reason", "clean"),
            "findings": (gate_res.get("scan") or {}).get("findings", []),
            "test_exit": (gate_res.get("test") or {}).get("exit_code"),
            "test_stdout": (gate_res.get("test") or {}).get("stdout", "").strip(),
            "test_stderr": (gate_res.get("test") or {}).get("stderr", "").strip(),
            "ledger_verified": ok_chain,
            "ledger_hash": gate_res.get("ledger_hash"),
        }
