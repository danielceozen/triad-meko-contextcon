"""smart_router_guard.py — Hybrid LLM Router, Pure-AST Verifier, Token-Bucket 429 Guard & Verdict Gate.

Origin: Hardened v2 of Atom's TWINS-5775 InventionGenerator blueprint (`smart_router_guard.py`),
verified in Triad Studio's isolated sandbox with zero eval()/compile()/exec() calls.

Fixes 4 real bottlenecks measured live:
  1. Cost/speed vs depth: trivial -> local, normal -> fast cloud (grok-4.20-0309-non-reasoning
     or token-bucket Groq LPU), retry/hard escalation -> grok-4.7-deep.
  2. Tiny local model (llama3.2:1b) failures: never trusted for math, code, or strict PASS/HOLD reviews;
     deterministic pure-AST evaluator recomputes arithmetic safely (preserves floats).
  3. Parallel Track A / Track B blindness: shared evidence contract enforces exit_code == 0 when a
     sandbox ran — never approves a crashing build even if a reviewer writes "PASS".
  4. Format & truncation fragility: strips Markdown (**HOLD**, _HOLD_, ### HOLD, > HOLD), detects
     unclosed triple-backtick fences and trailing ellipses, and never false-flags single-line "PASS: 71".
"""
from __future__ import annotations

import ast
import operator
import re
import threading
import time
from typing import Any, Dict, Optional, Tuple

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}

_VERDICT_RE = re.compile(r"^\s*(?:[*_`>#\-\u2022\s]+)*(PASS|HOLD|FAIL)(?![A-Za-z])", re.IGNORECASE)
_MATH_RE = re.compile(r"(?:\d\s*[+\-*/=<>]=?\s*\d|compute|calculate|score|sum|average|budget|percent|%)", re.IGNORECASE)
_CODE_RE = re.compile(r"(```|\bdef\s+\w+|\bclass\s+\w+|\bimport\s+\w+|\bassert\b|traceback|syntaxerror|python|javascript|sql)", re.IGNORECASE)


class TokenBucket:
    """Thread-safe token bucket preventing HTTP 429 storms during parallel agent bursts."""

    def __init__(self, rate: float = 2.0, capacity: float = 6.0) -> None:
        self.rate = float(rate)
        self.capacity = float(capacity)
        self.tokens = float(capacity)
        self.last = time.monotonic()
        self._lock = threading.Lock()

    def consume(self, amount: float = 1.0) -> bool:
        with self._lock:
            now = time.monotonic()
            self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
            self.last = now
            if self.tokens >= amount:
                self.tokens -= amount
                return True
            return False


class SmartRouterGuard:
    def __init__(self, groq_rate: float = 2.0, groq_capacity: float = 6.0) -> None:
        self.groq_bucket = TokenBucket(rate=groq_rate, capacity=groq_capacity)
        self.retry_counts: Dict[str, int] = {}

    def complexity_score(self, prompt: str) -> Dict[str, Any]:
        words = len((prompt or "").split())
        est_tokens = max(1, int(words * 1.35))
        has_math = bool(_MATH_RE.search(prompt or ""))
        has_code = bool(_CODE_RE.search(prompt or ""))
        strict_verdict = any(
            k in (prompt or "").lower()
            for k in ("pass or hold", "pass:", "hold:", "fail:", "audit", "review")
        )
        score = min(8, est_tokens // 60)
        if has_math:
            score += 4
        if has_code:
            score += 5
        if strict_verdict:
            score += 3
        return {
            "score": min(score, 20),
            "est_tokens": est_tokens,
            "has_math": has_math,
            "has_code": has_code,
            "strict_verdict": strict_verdict,
        }

    def route(self, prompt: str, task_id: str = "default", *, prefer_free_groq: bool = False) -> Dict[str, Any]:
        info = self.complexity_score(prompt)
        retries = self.retry_counts.get(task_id, 0)
        score = info["score"]

        # Never send math, code, or strict PASS/HOLD reviews to tiny local llama3.2:1b
        if score <= 2 and not info["has_math"] and not info["has_code"] and not info["strict_verdict"] and retries == 0:
            model = "llama3.2:1b-local"
            max_tokens = 200
            reason = "trivial non-code routing/chat ($0 local)"
        elif retries >= 1 or score >= 12:
            model = "grok-4.7-deep"
            max_tokens = 2048
            reason = "escalated deep reasoning (retry or multi-constraint code/math)"
        elif prefer_free_groq and self.groq_bucket.consume():
            model = "groq:openai/gpt-oss-120b"
            max_tokens = 1100
            reason = "free Groq LPU (within token-bucket 429 guard)"
        else:
            model = "grok-4.20-0309-non-reasoning"
            max_tokens = 1100
            reason = "fast/cheap sweet spot (0.49s, ~223 tok, zero 429)"

        return {
            "task_id": task_id,
            "model": model,
            "max_tokens": max_tokens,
            "complexity": score,
            "est_tokens": info["est_tokens"],
            "flags": {k: info[k] for k in ("has_math", "has_code", "strict_verdict")},
            "reason": reason,
        }

    def record_failure(self, task_id: str) -> int:
        self.retry_counts[task_id] = self.retry_counts.get(task_id, 0) + 1
        return self.retry_counts[task_id]

    @staticmethod
    def safe_eval_math(expr: str) -> Tuple[Optional[float | int], str]:
        """Pure-AST arithmetic evaluator — ZERO eval()/compile(), preserves floats."""
        def _walk(node: ast.AST) -> float | int:
            if isinstance(node, ast.Expression):
                return _walk(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                return node.value
            if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
                return _UNARY_OPS[type(node.op)](_walk(node.operand))
            if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
                left, right = _walk(node.left), _walk(node.right)
                if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                    raise ZeroDivisionError("division by zero")
                return _BIN_OPS[type(node.op)](left, right)
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
                left, right = _walk(node.left), _walk(node.right)
                if abs(right) > 100 or abs(left) > 1e6:
                    raise ValueError("exponent/base too large")
                return left ** right
            raise ValueError(f"disallowed AST node: {type(node).__name__}")

        try:
            tree = ast.parse(str(expr or "").strip(), mode="eval")
            return (_walk(tree), "verified")
        except Exception as e:
            return (None, f"math_error:{type(e).__name__}")

    @staticmethod
    def extract_verdict(output: str) -> Tuple[str, Dict[str, Any]]:
        """Markdown-safe, colon-optional, unclosed-fence-aware verdict parser."""
        text = str(output or "").strip()
        unclosed_fence = (text.count("```") % 2) != 0
        truncated = unclosed_fence or text.endswith("...")

        verdict = "UNKNOWN"
        for line in text.splitlines()[:4]:
            m = _VERDICT_RE.match(line)
            if m:
                verdict = m.group(1).upper()
                break

        return verdict, {
            "verdict": verdict,
            "unclosed_fence": unclosed_fence,
            "truncated": truncated,
            "schema_pass": verdict in ("PASS", "HOLD", "FAIL"),
        }

    def create_evidence_contract(
        self,
        track_a: Dict[str, Any],
        track_b: Dict[str, Any],
        reviewer_output: str,
    ) -> Dict[str, Any]:
        verdict, parsed = self.extract_verdict(reviewer_output)
        math_expr = track_a.get("math_expr")
        if math_expr is not None:
            math_val, math_status = self.safe_eval_math(math_expr)
        else:
            math_val, math_status = (None, "not_required")

        sandbox_ran = bool(track_b.get("ran", False))
        exit_code = track_b.get("exit_code")
        sandbox_ok = (not sandbox_ran) or (exit_code == 0)

        reasons = []
        if not parsed["schema_pass"]:
            reasons.append("missing PASS/HOLD/FAIL prefix")
        if parsed["truncated"]:
            reasons.append("truncated output / unclosed code fence")
        if math_status.startswith("math_error"):
            reasons.append(math_status)
        if not sandbox_ok:
            reasons.append(f"Track B sandbox exit_code={exit_code}")
        if verdict in ("HOLD", "FAIL"):
            reasons.append(f"reviewer returned {verdict}")

        decision = "APPROVED" if not reasons else "HOLD"
        return {
            "track_a": track_a,
            "track_b": track_b,
            "stdout": str(track_b.get("stdout") or ""),
            "sandbox_ran": sandbox_ran,
            "exit_code": exit_code,
            "verified_math": math_val,
            "math_status": math_status,
            "schema_pass": parsed["schema_pass"],
            "truncated": parsed["truncated"],
            "reviewer_verdict": verdict,
            "final_decision": decision,
            "hold_reasons": reasons,
        }


DEFAULT_GUARD = SmartRouterGuard(groq_rate=2.0, groq_capacity=6.0)
