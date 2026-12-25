"""sandbox_runner.py — Real isolated Python test sandbox + pure-Python 2-qubit statevector simulator.

Security design:
  - Runs code in a fresh TemporaryDirectory with a scrubbed environment (NO API keys, tokens, or MONGO_URI leaked into user code!)
  - Enforces strict execution timeout and stdout/stderr truncation caps.
  - Pure-Python 2-qubit quantum circuit simulator uses real complex linear algebra (Hadamard, Pauli-X, CNOT, Born-rule probabilities) — honest simulation, never disguised as physical quantum hardware.
"""
from __future__ import annotations

import cmath
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

_ALLOWED_ENV_KEYS = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL")


def _scrubbed_env() -> Dict[str, str]:
    env = {k: os.environ[k] for k in _ALLOWED_ENV_KEYS if k in os.environ}
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_python_sandbox(code: str, timeout: float = 10.0, max_output: int = 8000) -> Dict[str, Any]:
    """Execute Python code in an isolated tempdir with scrubbed env vars and timeout."""
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="triad_sb_") as tmp:
        script = Path(tmp) / "sandbox_job.py"
        script.write_text(str(code or ""), encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(script)],
                cwd=tmp,
                env=_scrubbed_env(),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return {
                "ok": proc.returncode == 0,
                "exit_code": proc.returncode,
                "stdout": (proc.stdout or "")[:max_output],
                "stderr": (proc.stderr or "")[:max_output],
                "duration_ms": int((time.time() - t0) * 1000),
                "isolated_env_keys": sorted(_scrubbed_env().keys()),
            }
        except subprocess.TimeoutExpired as e:
            return {
                "ok": False,
                "exit_code": -1,
                "stdout": (e.stdout or "")[:max_output] if isinstance(e.stdout, str) else "",
                "stderr": f"Timed out after {timeout}s",
                "duration_ms": int((time.time() - t0) * 1000),
                "isolated_env_keys": sorted(_scrubbed_env().keys()),
            }


def simulate_2qubit_circuit(gates: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Real complex-amplitude 2-qubit statevector simulator (defaults to Bell state |Φ+> = (|00>+|11>)/√2)."""
    if not gates:
        gates = [{"gate": "H", "target": 0}, {"gate": "CNOT", "control": 0, "target": 1}]
    # Basis ordering: [|00>, |01>, |10>, |11>]
    state: List[complex] = [1 + 0j, 0 + 0j, 0 + 0j, 0 + 0j]
    inv_s2 = 1.0 / math.sqrt(2.0)

    def apply_h(target: int) -> None:
        nonlocal state
        nxt = [0j, 0j, 0j, 0j]
        bit = 1 << (1 - target)
        for i in range(4):
            j = i ^ bit
            if i & bit == 0:
                a, b = state[i], state[j]
                nxt[i] = (a + b) * inv_s2
                nxt[j] = (a - b) * inv_s2
        state = nxt

    def apply_x(target: int) -> None:
        nonlocal state
        nxt = [0j, 0j, 0j, 0j]
        bit = 1 << (1 - target)
        for i in range(4):
            nxt[i ^ bit] = state[i]
        state = nxt

    def apply_cnot(control: int, target: int) -> None:
        nonlocal state
        nxt = [0j, 0j, 0j, 0j]
        cbit = 1 << (1 - control)
        tbit = 1 << (1 - target)
        for i in range(4):
            nxt[i ^ tbit if (i & cbit) else i] = state[i]
        state = nxt

    for g in gates:
        name = str(g.get("gate") or "").upper()
        if name == "H":
            apply_h(int(g.get("target", 0)))
        elif name == "X":
            apply_x(int(g.get("target", 0)))
        elif name == "CNOT":
            apply_cnot(int(g.get("control", 0)), int(g.get("target", 1)))
        else:
            raise ValueError(f"Unsupported gate: {name!r} (supported: H, X, CNOT)")

    labels = ["|00>", "|01>", "|10>", "|11>"]
    probs = {labels[i]: round(abs(state[i]) ** 2, 6) for i in range(4)}
    amps = {labels[i]: f"{state[i].real:+.4f}{state[i].imag:+.4f}j" for i in range(4)}
    return {"simulator": "pure_python_statevector_2qubit", "gates": gates, "amplitudes": amps, "probabilities": probs}
