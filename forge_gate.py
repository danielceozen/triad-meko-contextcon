"""forge_gate.py — Runnable Python prototype of Atom's GuardianForge "Ledger-First Dry-Run Gate".

Zero external dependencies (stdlib only). Works on Windows 10 Home & Pro (no Hyper-V needed).
Fixes the worst 2025-2026 enterprise AI coding risks in ONE testable pipeline:
  1. Forge Ledger:      Append-only SHA-256 hash-chained JSONL transaction log (tamper-evident).
  2. BlastRadius Scan:  Blocks/flags hardcoded secrets, eval/exec/shell=True, SQLi, XSS, SSRF,
                        destructive deletes/DROP TABLE, and suspicious/unlisted package installs.
  3. DryRun Arena:      Applies proposed multi-file edits to an isolated temp copy FIRST
                        (blocks ../ path traversal), runs optional checks in scrubbed env,
                        and auto-discards on failure or veto.
  4. OwnerGate:         Refuses to write ANY real target file unless dry-run + scan pass
                        AND explicit owner approval is supplied; signs the ledger entry.
"""
from __future__ import annotations

import ast
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_SAFE_ENV_KEYS = ("PATH", "PATHEXT", "PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE", "SYSTEMROOT", "TEMP", "TMP", "WINDIR")

# Use Python's real built-in stdlib list (Python 3.10+) for accurate slopsquatting checks
_KNOWN_SAFE_IMPORTS = set(getattr(__import__("sys"), "stdlib_module_names", ())) | {
    "ast", "base64", "collections", "concurrent", "dataclasses", "datetime", "functools",
    "hashlib", "hmac", "html", "http", "io", "itertools", "json", "logging", "math", "operator",
    "os", "pathlib", "re", "shutil", "sqlite3", "ssl", "subprocess", "sys", "tempfile",
    "threading", "time", "typing", "unittest", "urllib", "uuid", "wave", "zipfile",
}

_SECURITY_RULES: List[Tuple[str, str, re.Pattern[str]]] = [
    ("CRITICAL", "hardcoded_secret", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9_-]{20,}|xai-[A-Za-z0-9_-]{20,}|mko_tkn_[A-Za-z0-9_-]{12,})")),
    ("CRITICAL", "hardcoded_db_uri", re.compile(r"mongodb(?:\+srv)?://[^\s\"']+", re.I)),
    ("CRITICAL", "destructive_sql", re.compile(r"\b(?:DROP\s+(?:TABLE|DATABASE|SCHEMA)|TRUNCATE\s+TABLE)\b", re.I)),
    ("CRITICAL", "destructive_fs", re.compile(r"\b(?:rm\s+-rf\s+/|shutil\.rmtree\s*\(\s*['\"][A-Za-z]:\\|Remove-Item\s+.*-Recurse.*-Force)", re.I)),
    ("HIGH", "ssrf_metadata_url", re.compile(r"https?://169\.254\.169\.254", re.I)),
    ("HIGH", "xss_sink", re.compile(r"(?:\.innerHTML\s*=|dangerouslySetInnerHTML|document\.write\s*\()")),
    ("HIGH", "sqli_fstring", re.compile(r"(?:execute|executemany)\s*\(\s*f[\"'].*(?:SELECT|INSERT|UPDATE|DELETE)", re.I)),
    ("HIGH", "shell_true", re.compile(r"subprocess\.\w+\([^)]*shell\s*=\s*True", re.S)),
    ("HIGH", "os_system", re.compile(r"\bos\.system\s*\(")),
]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_rel_path(rel: str) -> Path:
    """Reject absolute paths, drive letters, and .. escapes."""
    raw = str(rel or "").replace("\\", "/").strip()
    if not raw or raw.startswith("/") or ":" in raw:
        raise ValueError(f"Unsafe path rejected: {rel!r}")
    p = Path(raw)
    if any(part == ".." for part in p.parts):
        raise ValueError(f"Path traversal rejected: {rel!r}")
    return p


class ForgeLedger:
    """Append-only SHA-256 hash-chained JSONL ledger (tamper-evident)."""

    def __init__(self, ledger_path: Path, signing_key: bytes) -> None:
        self.path = Path(ledger_path)
        self.signing_key = signing_key
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _last_hash(self) -> str:
        if not self.path.exists():
            return "GENESIS"
        lines = [ln for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            return "GENESIS"
        return json.loads(lines[-1])["entry_hash"]

    def append(self, entry_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        prev_hash = self._last_hash()
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "type": entry_type,
            "prev_hash": prev_hash,
            "payload": payload,
        }
        canonical = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8")
        entry_hash = _sha256_bytes(canonical)
        sig = hmac.new(self.signing_key, entry_hash.encode("ascii"), hashlib.sha256).hexdigest()
        full = {**record, "entry_hash": entry_hash, "owner_sig": sig}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(full, sort_keys=True) + "\n")
        return full

    def verify_chain(self) -> Tuple[bool, str]:
        if not self.path.exists():
            return True, "empty_ledger"
        expected_prev = "GENESIS"
        for idx, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            obj = json.loads(line)
            if obj.get("prev_hash") != expected_prev:
                return False, f"chain_break_at_line_{idx}"
            base = {k: obj[k] for k in ("ts", "type", "prev_hash", "payload")}
            canonical = json.dumps(base, sort_keys=True, separators=(",", ":")).encode("utf-8")
            recalc = _sha256_bytes(canonical)
            if obj.get("entry_hash") != recalc:
                return False, f"hash_mismatch_at_line_{idx}"
            expected_sig = hmac.new(self.signing_key, recalc.encode("ascii"), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(str(obj.get("owner_sig") or ""), expected_sig):
                return False, f"signature_invalid_at_line_{idx}"
            expected_prev = recalc
        return True, "chain_verified"


def scan_blast_radius(
    proposed_edits: Dict[str, str],
    allowed_packages: Optional[set[str]] = None,
) -> Dict[str, Any]:
    """Static OWASP + secret + destructive + AST eval/exec + slopsquatting check."""
    findings: List[Dict[str, str]] = []
    allow = set(_KNOWN_SAFE_IMPORTS) | set(allowed_packages or ())

    for rel, content in proposed_edits.items():
        _safe_rel_path(rel)
        # Regex security rules
        for sev, rule_id, pat in _SECURITY_RULES:
            if pat.search(content):
                findings.append({"file": rel, "severity": sev, "rule": rule_id})
        # Python AST checks (eval/exec/compile + unknown imports -> slopsquatting warning)
        if rel.lower().endswith(".py"):
            try:
                tree = ast.parse(content, filename=rel)
            except SyntaxError as e:
                findings.append({"file": rel, "severity": "CRITICAL", "rule": f"syntax_error_line_{e.lineno}"})
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec", "compile"):
                    findings.append({"file": rel, "severity": "CRITICAL", "rule": f"forbidden_call_{node.func.id}"})
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top not in allow:
                            findings.append({"file": rel, "severity": "WARN", "rule": f"unlisted_import:{top}"})
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    top = node.module.split(".")[0]
                    if top not in allow:
                        findings.append({"file": rel, "severity": "WARN", "rule": f"unlisted_import:{top}"})

    blocked = any(f["severity"] in ("CRITICAL", "HIGH") for f in findings)
    return {
        "files_touched": sorted(proposed_edits.keys()),
        "total_bytes": sum(len(v.encode("utf-8")) for v in proposed_edits.values()),
        "findings": findings,
        "blocked": blocked,
    }


def apply_with_dry_run_gate(
    repo_dir: Path,
    proposed_edits: Dict[str, str],
    ledger: ForgeLedger,
    *,
    test_cmd: Optional[List[str]] = None,
    allowed_packages: Optional[set[str]] = None,
    owner_approved: bool = False,
) -> Dict[str, Any]:
    """Run BlastRadius -> DryRun Arena (temp copy + scrubbed env) -> OwnerGate -> Signed Ledger."""
    repo = Path(repo_dir).resolve()
    try:
        scan = scan_blast_radius(proposed_edits, allowed_packages=allowed_packages)
    except ValueError as e:
        entry = ledger.append("REJECTED_PATH", {"error": str(e)})
        return {"status": "BLOCKED", "reason": str(e), "applied": False, "ledger_hash": entry["entry_hash"]}

    if scan["blocked"]:
        entry = ledger.append("BLOCKED_SCAN", {"scan": scan})
        return {"status": "BLOCKED", "reason": "security_scan_failed", "scan": scan, "applied": False, "ledger_hash": entry["entry_hash"]}

    # Dry-run in isolated temp replica (real repo NOT touched yet!)
    test_result: Dict[str, Any] = {"ran": False, "exit_code": 0, "stdout": "", "stderr": ""}
    before_after_hashes: Dict[str, Dict[str, str]] = {}
    with tempfile.TemporaryDirectory(prefix="forge_dryrun_") as tmp:
        arena = Path(tmp) / "repo"
        shutil.copytree(repo, arena, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
        for rel, content in proposed_edits.items():
            safe_rel = _safe_rel_path(rel)
            orig_file = repo / safe_rel
            before_h = _sha256_bytes(orig_file.read_bytes()) if orig_file.exists() else "ABSENT"
            dst = arena / safe_rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            data = content.encode("utf-8")
            dst.write_bytes(data)
            before_after_hashes[str(safe_rel)] = {"before": before_h, "after": _sha256_bytes(data)}

        if test_cmd:
            safe_env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
            safe_env["PYTHONDONTWRITEBYTECODE"] = "1"
            safe_env["PYTHONNOUSERSITE"] = "1"
            proc = subprocess.run(test_cmd, cwd=str(arena), env=safe_env, capture_output=True, text=True, timeout=20)
            test_result = {
                "ran": True,
                "exit_code": proc.returncode,
                "stdout": proc.stdout[:400],
                "stderr": proc.stderr[:400],
            }
            if proc.returncode != 0:
                entry = ledger.append("DRYRUN_FAILED", {"scan": scan, "test": test_result, "hashes": before_after_hashes})
                return {"status": "BLOCKED", "reason": "dryrun_test_failed", "test": test_result, "scan": scan, "applied": False, "ledger_hash": entry["entry_hash"]}

    # OwnerGate: even if clean + dry-run passed, require explicit owner approval before touching real repo!
    if not owner_approved:
        entry = ledger.append("AWAITING_OWNER", {"scan": scan, "test": test_result, "hashes": before_after_hashes})
        return {"status": "AWAITING_OWNER", "reason": "explicit_owner_approval_required", "scan": scan, "test": test_result, "applied": False, "ledger_hash": entry["entry_hash"]}

    # Apply atomically to real repo & record signed commit in ForgeLedger
    for rel, content in proposed_edits.items():
        dst = repo / _safe_rel_path(rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp_f = dst.with_suffix(dst.suffix + ".forge_tmp")
        tmp_f.write_bytes(content.encode("utf-8"))
        tmp_f.replace(dst)

    entry = ledger.append("APPLIED_SIGNED", {"scan": scan, "test": test_result, "hashes": before_after_hashes})
    return {"status": "APPLIED", "scan": scan, "test": test_result, "applied": True, "ledger_hash": entry["entry_hash"]}


if __name__ == "__main__":
    import sys

    with tempfile.TemporaryDirectory(prefix="forge_demo_") as root_tmp:
        root = Path(root_tmp)
        repo = root / "sample_repo"
        repo.mkdir()
        (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        ledger = ForgeLedger(root / "forge-ledger" / "ledger.jsonl", signing_key=os.urandom(32))

        # 1. Path traversal attack -> BLOCKED, real repo untouched!
        r1 = apply_with_dry_run_gate(repo, {"../escape.txt": "pwn"}, ledger, owner_approved=True)
        assert r1["status"] == "BLOCKED" and not r1["applied"], r1
        print("[PASS] 1. Path traversal blocked")

        # 2. Bad AI edit (eval + secret + DROP TABLE + slopsquatting import) -> BLOCKED!
        evil = "import fake_slop_pkg_999\nKEY = 'xai-" + "A" * 24 + "'\neval('1+1')\nSQL = 'DROP TABLE users'\n"
        r2 = apply_with_dry_run_gate(repo, {"evil.py": evil}, ledger, owner_approved=True)
        assert r2["status"] == "BLOCKED" and not (repo / "evil.py").exists(), r2
        rules = {f["rule"] for f in r2["scan"]["findings"]}
        assert {"hardcoded_secret", "destructive_sql", "forbidden_call_eval", "unlisted_import:fake_slop_pkg_999"} <= rules, rules
        print("[PASS] 2. Blocked secret + eval + DROP TABLE + slopsquat import:", sorted(rules))

        # 3. Clean edit with FAILING dry-run test -> BLOCKED & auto-rolled back!
        r3 = apply_with_dry_run_gate(
            repo,
            {"calc.py": "def add(a, b):\n    return a - b\n"},
            ledger,
            test_cmd=[sys.executable, "-c", "import calc; assert calc.add(2, 3) == 5"],
            owner_approved=True,
        )
        assert r3["status"] == "BLOCKED" and "a + b" in (repo / "calc.py").read_text(encoding="utf-8"), r3
        print("[PASS] 3. Failing dry-run blocked & real calc.py stayed intact")

        # 4. Clean edit passing dry-run, NO owner approval -> AWAITING_OWNER (real file untouched!)
        good_code = "def add(a, b):\n    return a + b\ndef mul(a, b):\n    return a * b\n"
        r4 = apply_with_dry_run_gate(
            repo,
            {"calc.py": good_code},
            ledger,
            test_cmd=[sys.executable, "-c", "import calc; assert calc.add(2, 3) == 5 and calc.mul(3, 4) == 12"],
            owner_approved=False,
        )
        assert r4["status"] == "AWAITING_OWNER" and "mul" not in (repo / "calc.py").read_text(encoding="utf-8"), r4
        print("[PASS] 4. OwnerGate held clean edit until explicit approval")

        # 5. Clean edit + passing dry-run + explicit owner approval -> APPLIED + signed ledger!
        r5 = apply_with_dry_run_gate(
            repo,
            {"calc.py": good_code},
            ledger,
            test_cmd=[sys.executable, "-c", "import calc; assert calc.add(2, 3) == 5 and calc.mul(3, 4) == 12"],
            owner_approved=True,
        )
        assert r5["status"] == "APPLIED" and "mul" in (repo / "calc.py").read_text(encoding="utf-8"), r5
        ok_chain, msg = ledger.verify_chain()
        assert ok_chain, msg
        print("[PASS] 5. Approved edit applied & hash-chained ledger verified:", msg)

        # 6. Tamper with ledger entry -> chain check CATCHES IT immediately!
        raw_lines = ledger.path.read_text(encoding="utf-8").splitlines()
        raw_lines[0] = raw_lines[0].replace("REJECTED_PATH", "TAMPERED")
        ledger.path.write_text("\n".join(raw_lines) + "\n", encoding="utf-8")
        ok_tamper, tamper_msg = ledger.verify_chain()
        assert not ok_tamper, "Tamper should have failed!"
        print("[PASS] 6. Ledger tamper detected immediately:", tamper_msg)

        print("\nALL 6 GUARDIANFORGE (forge_gate.py) TESTS PASSED!")
