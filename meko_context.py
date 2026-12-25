"""meko_context.py — Shared context, artifacts, decision tracing & self-learning layer for Yugabyte Meko.

Connects to Meko via MCP HTTP (https://mcp.mekodata.ai/mcp or local http://127.0.0.1:7777/mcp).
When MEKO_MODE=local_preview (or no Meko server/API key is configured during offline testing),
uses a clearly labeled local JSON store so the entire workflow, tests, and audit receipt
generator can run end-to-end with zero secrets.

Includes a built-in secret scrubber so API keys, tokens, and connection URIs are redacted
before ANY memory, artifact, or decision trace is stored or sent to Meko.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
LOCAL_STORE = ROOT / ".meko_local_preview.json"

_SECRET_PATTERNS = [
    re.compile(r"\bxai-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgsk_[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"mongodb(?:\+srv)?://[^\s\"']+", re.IGNORECASE),
    re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*[^\s\"',;]{8,}"),
]


def scrub_secrets(text: str) -> str:
    """Redact common API keys, tokens, and database URIs before persisting context."""
    cleaned = str(text or "")
    for pat in _SECRET_PATTERNS:
        cleaned = pat.sub("[REDACTED_SECRET]", cleaned)
    return cleaned


def approx_tokens(text: str) -> int:
    """Rough char-to-token estimate (~4 chars/token) for comparative efficiency reporting."""
    return max(1, (len(str(text or "")) + 3) // 4) if text else 0


class MekoContextClient:
    def __init__(
        self,
        datapack: str = "triad-coding-standards",
        mcp_url: Optional[str] = None,
        api_key: Optional[str] = None,
        store_path: Optional[Path] = None,
    ) -> None:
        self.datapack = datapack
        self.mcp_url = (mcp_url or os.environ.get("MEKO_MCP_URL") or "https://mcp.mekodata.ai/mcp").strip()
        self.api_key = (api_key if api_key is not None else os.environ.get("MEKO_API_KEY", "")).strip()
        self.force_preview = os.environ.get("MEKO_MODE", "").strip().lower() == "local_preview"
        self.store_path = Path(store_path) if store_path else LOCAL_STORE
        self.last_backend = "uninitialized"
        self._req_id = 0

    def _use_live_meko(self) -> bool:
        if self.force_preview:
            return False
        if self.mcp_url.startswith("http://127.0.0.1") or self.mcp_url.startswith("http://localhost"):
            return True
        return bool(self.api_key)

    def _mcp_call(self, tool_name: str, arguments: Dict[str, Any], timeout: float = 15.0) -> Any:
        self._req_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(
            self.mcp_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        if "data:" in raw and not raw.lstrip().startswith("{"):
            for line in reversed(raw.splitlines()):
                if line.startswith("data:"):
                    raw = line[5:].strip()
                    break
        data = json.loads(raw)
        if "error" in data:
            raise RuntimeError(f"Meko MCP error: {data['error']}")
        return data.get("result")

    def _empty_state(self) -> Dict[str, Any]:
        return {
            "datapack": self.datapack,
            "memories": [],
            "decisions": [],
            "artifacts": [],
            "feedback": [],
            "metrics": {"searches": 0, "tokens_full_corpus": 0, "tokens_retrieved": 0},
        }

    def _load_preview(self) -> Dict[str, Any]:
        if self.store_path.exists():
            data = json.loads(self.store_path.read_text(encoding="utf-8"))
            for k, v in self._empty_state().items():
                data.setdefault(k, v)
            return data
        return self._empty_state()

    def _save_preview(self, state: Dict[str, Any]) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        self.store_path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    def add_memory(self, agent: str, text: str, tags: Optional[List[str]] = None) -> Dict[str, Any]:
        safe_text = scrub_secrets(text)
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if self._use_live_meko():
            res = self._mcp_call(
                "add_memory",
                {"datapack": self.datapack, "content": f"[{agent}] {safe_text}", "tags": tags or []},
            )
            self.last_backend = f"meko_live ({self.mcp_url})"
            return {"backend": self.last_backend, "entry": {"ts": ts, "agent": agent, "text": safe_text, "tags": tags or []}, "meko_result": res}

        state = self._load_preview()
        entry_id = f"mem-{len(state['memories']) + 1:03d}"
        entry = {
            "id": entry_id,
            "ts": ts,
            "agent": agent,
            "datapack": self.datapack,
            "text": safe_text,
            "tags": tags or [],
            "confidence": 1,
            "status": "active",
        }
        state["memories"].append(entry)
        self._save_preview(state)
        self.last_backend = "local_preview"
        return {"backend": self.last_backend, "entry": entry}

    def add_artifact(self, agent: str, title: str, content: str, kind: str = "spec") -> Dict[str, Any]:
        safe_content = scrub_secrets(content)
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        summary = f"ARTIFACT [{kind}] {title} (by {agent}): {safe_content}"
        if self._use_live_meko():
            res = self._mcp_call(
                "add_memory",
                {"datapack": self.datapack, "content": summary, "tags": ["artifact", kind]},
            )
            self.last_backend = f"meko_live ({self.mcp_url})"
            return {"backend": self.last_backend, "title": title, "meko_result": res}

        state = self._load_preview()
        art_id = f"art-{len(state['artifacts']) + 1:03d}"
        art = {"id": art_id, "ts": ts, "agent": agent, "title": title, "kind": kind, "content": safe_content}
        state["artifacts"].append(art)
        state["memories"].append(
            {
                "id": f"mem-{len(state['memories']) + 1:03d}",
                "ts": ts,
                "agent": agent,
                "datapack": self.datapack,
                "text": summary,
                "tags": ["artifact", kind],
                "confidence": 1,
                "status": "active",
            }
        )
        self._save_preview(state)
        self.last_backend = "local_preview"
        return {"backend": self.last_backend, "artifact": art}

    def record_decision(self, agent: str, topic: str, decision: str, rationale: str) -> Dict[str, Any]:
        safe_decision = scrub_secrets(decision)
        safe_rationale = scrub_secrets(rationale)
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        summary = f"DECISION [{topic}] by {agent}: {safe_decision} | Rationale: {safe_rationale}"
        if self._use_live_meko():
            res = self._mcp_call(
                "add_memory",
                {"datapack": self.datapack, "content": summary, "tags": ["decision", topic.lower().replace(" ", "-")]},
            )
            self.last_backend = f"meko_live ({self.mcp_url})"
            return {"backend": self.last_backend, "summary": summary, "meko_result": res}

        state = self._load_preview()
        dec_id = f"dec-{len(state['decisions']) + 1:03d}"
        record = {
            "id": dec_id,
            "ts": ts,
            "agent": agent,
            "datapack": self.datapack,
            "topic": topic,
            "decision": safe_decision,
            "rationale": safe_rationale,
        }
        state["decisions"].append(record)
        state["memories"].append(
            {
                "id": f"mem-{len(state['memories']) + 1:03d}",
                "ts": ts,
                "agent": agent,
                "datapack": self.datapack,
                "text": summary,
                "tags": ["decision", topic.lower().replace(" ", "-")],
                "confidence": 1,
                "status": "active",
            }
        )
        self._save_preview(state)
        self.last_backend = "local_preview"
        return {"backend": self.last_backend, "record": record}

    def add_feedback(self, agent: str, memory_id: str, outcome: str = "verified", note: str = "") -> Dict[str, Any]:
        """Self-learning loop: reinforce verified fixes or mark outdated entries superseded."""
        safe_note = scrub_secrets(note)
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if self._use_live_meko():
            res = self._mcp_call(
                "add_memory",
                {"datapack": self.datapack, "content": f"FEEDBACK [{outcome}] on {memory_id} by {agent}: {safe_note}", "tags": ["feedback", outcome]},
            )
            self.last_backend = f"meko_live ({self.mcp_url})"
            return {"backend": self.last_backend, "meko_result": res}

        state = self._load_preview()
        fb = {"ts": ts, "agent": agent, "memory_id": memory_id, "outcome": outcome, "note": safe_note}
        state["feedback"].append(fb)
        for m in state["memories"]:
            if m.get("id") == memory_id:
                if outcome == "verified":
                    m["confidence"] = int(m.get("confidence", 1)) + 1
                elif outcome == "superseded":
                    m["status"] = "superseded"
                    m["confidence"] = max(0, int(m.get("confidence", 1)) - 1)
                break
        self._save_preview(state)
        self.last_backend = "local_preview"
        return {"backend": self.last_backend, "feedback": fb}

    def search(self, query: str, top_k: int = 3) -> Dict[str, Any]:
        if self._use_live_meko():
            res = self._mcp_call("search", {"datapack": self.datapack, "query": query, "limit": top_k})
            self.last_backend = f"meko_live ({self.mcp_url})"
            return {"backend": self.last_backend, "query": query, "results": res}

        state = self._load_preview()
        q_terms = {t for t in re.findall(r"[a-z0-9_]+", query.lower()) if len(t) > 2}
        active = [m for m in state["memories"] if m.get("status", "active") == "active"]
        scored = []
        for m in active:
            hay = f"{m.get('agent', '')} {m.get('text', '')} {' '.join(m.get('tags', []))}".lower()
            term_hits = sum(1 for t in q_terms if t in hay)
            if term_hits > 0 or not q_terms:
                # Self-learning boost: verified items rank higher on ties
                rank = term_hits * 10 + int(m.get("confidence", 1))
                scored.append((rank, m))
        scored.sort(key=lambda x: x[0], reverse=True)
        picked = [m for _, m in scored[:top_k]]

        full_tokens = sum(approx_tokens(m.get("text", "")) for m in active)
        picked_tokens = sum(approx_tokens(m.get("text", "")) for m in picked)
        state["metrics"]["searches"] = int(state["metrics"].get("searches", 0)) + 1
        state["metrics"]["tokens_full_corpus"] = int(state["metrics"].get("tokens_full_corpus", 0)) + full_tokens
        state["metrics"]["tokens_retrieved"] = int(state["metrics"].get("tokens_retrieved", 0)) + picked_tokens
        self._save_preview(state)

        self.last_backend = "local_preview"
        return {
            "backend": self.last_backend,
            "query": query,
            "results": picked,
            "tokens_full_corpus": full_tokens,
            "tokens_retrieved": picked_tokens,
        }

    def stats(self) -> Dict[str, Any]:
        if self._use_live_meko():
            return {"backend": f"meko_live ({self.mcp_url})", "datapack": self.datapack}
        state = self._load_preview()
        full = int(state["metrics"].get("tokens_full_corpus", 0))
        ret = int(state["metrics"].get("tokens_retrieved", 0))
        pct_saved = round((1.0 - (ret / full)) * 100.0, 1) if full > 0 else 0.0
        return {
            "backend": "local_preview",
            "datapack": self.datapack,
            "memories": len(state["memories"]),
            "decisions": len(state["decisions"]),
            "artifacts": len(state["artifacts"]),
            "feedback_events": len(state["feedback"]),
            "searches": int(state["metrics"].get("searches", 0)),
            "tokens_without_meko_est": full,
            "tokens_with_meko_est": ret,
            "token_reduction_pct": pct_saved,
        }

    def export_audit_receipt(self, out_dir: Path = ROOT / "artifacts") -> Dict[str, str]:
        """Write an auditable Markdown + JSON receipt of all decisions, artifacts, and metrics."""
        out_dir.mkdir(parents=True, exist_ok=True)
        st = self.stats()
        state = self._load_preview() if not self._use_live_meko() else {"decisions": [], "artifacts": [], "feedback": []}

        json_path = out_dir / "audit_receipt.json"
        md_path = out_dir / "audit_receipt.md"
        payload = {"datapack": self.datapack, "stats": st, "decisions": state.get("decisions", []), "artifacts": state.get("artifacts", []), "feedback": state.get("feedback", [])}
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        lines = [
            "# Triad + Meko Audit Receipt",
            "",
            f"- **Datapack:** `{self.datapack}`",
            f"- **Backend:** `{st.get('backend')}`",
            f"- **Memories:** {st.get('memories', 'live')} | **Decisions:** {st.get('decisions', 'live')} | **Artifacts:** {st.get('artifacts', 'live')} | **Feedback Events:** {st.get('feedback_events', 'live')}",
            f"- **Token Efficiency (est.):** {st.get('tokens_with_meko_est', 0)} retrieved vs {st.get('tokens_without_meko_est', 0)} full corpus (**{st.get('token_reduction_pct', 0)}% saved**)",
            "",
            "## Decision Trace",
        ]
        for d in state.get("decisions", []):
            lines.append(f"- **`{d['id']}` ({d['agent']} — {d['topic']}):** {d['decision']} _(Rationale: {d['rationale']})_")
        lines.append("")
        lines.append("## Artifacts")
        for a in state.get("artifacts", []):
            lines.append(f"- **`{a['id']}` [{a['kind']}] {a['title']} ({a['agent']}):** {a['content']}")
        lines.append("")
        lines.append("## Self-Learning Feedback Loop")
        for f in state.get("feedback", []):
            lines.append(f"- `{f['memory_id']}` marked **`{f['outcome']}`** by **{f['agent']}** — {f['note']}")
        md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return {"json": str(json_path), "markdown": str(md_path)}
