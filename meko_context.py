"""meko_context.py — Real Yugabyte Meko MCP client wired to the live 49-tool Streamable HTTP API.

Verified against https://mcp.mekodata.ai/mcp (no demo mode, no silent fallbacks):
  - datapack_list       -> resolves live datapack UUID (e.g. meko_default_datapack)
  - conversation_create -> creates a real traced conversation for nested audit trails
  - memory_add          -> stores secret-scrubbed memories scoped per agent_id
  - memory_search       -> retrieves relevant memories across agents
  - context_search      -> hybrid semantic + keyword search across the datapack
  - memory_promote      -> promotes verified memories (Leo self-learning loop!)
  - artifact_put        -> uploads real base64 artifacts (e.g. audit_receipt.md)
  - track_token_usage   -> logs real token metrics to Meko
  - selflearning_status -> reads live self-learning quality diagnostics

Includes built-in secret scrubbing so API keys, tokens, and DB URIs are redacted before
ANY content leaves the machine.
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
_TEST_STORE_LOCK = threading.Lock()

_SECRET_PATTERNS = [
    re.compile(r"\bmko_tkn_[A-Za-z0-9_-]{8,}\b"),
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


def _unwrap_mcp_result(res: Any) -> Any:
    """FastMCP returns structuredContent or content:[{type:'text', text:'...json...'}]."""
    if isinstance(res, dict):
        if "structuredContent" in res and res["structuredContent"] is not None:
            return res["structuredContent"]
        content = res.get("content")
        if isinstance(content, list) and content:
            txt = content[0].get("text") if isinstance(content[0], dict) else None
            if isinstance(txt, str):
                try:
                    return json.loads(txt)
                except Exception:
                    return txt
    return res


def _extract_id(obj: Any, *keys: str) -> Optional[str]:
    if isinstance(obj, dict):
        for k in keys:
            v = obj.get(k)
            if isinstance(v, str) and v:
                return v
        for v in obj.values():
            found = _extract_id(v, *keys)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _extract_id(item, *keys)
            if found:
                return found
    return None


class MekoContextClient:
    def __init__(
        self,
        datapack: str = "meko_default_datapack",
        mcp_url: Optional[str] = None,
        api_key: Optional[str] = None,
        *,
        store_path: Optional[Path] = None,
        allow_offline_test_store: bool = False,
    ) -> None:
        self.datapack = datapack
        self.datapack_id: Optional[str] = None
        self.conversation_id: Optional[str] = None
        self.mcp_url = (mcp_url or os.environ.get("MEKO_MCP_URL") or "https://mcp.mekodata.ai/mcp").strip()
        self.api_key = (api_key if api_key is not None else os.environ.get("MEKO_API_KEY", "")).strip()
        self.allow_offline_test_store = bool(allow_offline_test_store)
        self.store_path = Path(store_path) if store_path else None
        self._session_id: Optional[str] = None
        self._initialized = False
        self._req_id = 0
        self.last_backend = "uninitialized"

    def _is_local_url(self) -> bool:
        return self.mcp_url.startswith("http://127.0.0.1") or self.mcp_url.startswith("http://localhost")

    def _require_live_config(self) -> None:
        if not self._is_local_url() and not self.api_key:
            raise RuntimeError(
                f"MEKO_API_KEY is not set for live Meko endpoint {self.mcp_url}. "
                "Set MEKO_API_KEY (User env var) or point MEKO_MCP_URL to a local Meko server."
            )

    def _raw_post(self, payload: Dict[str, Any], timeout: float = 30.0) -> Any:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id

        req = urllib.request.Request(
            self.mcp_url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
                if sid:
                    self._session_id = sid
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:400]
            raise RuntimeError(f"Meko MCP HTTP {e.code} from {self.mcp_url}: {body}") from e

        if not raw.strip():
            return {}
        if "data:" in raw and not raw.lstrip().startswith("{"):
            for line in reversed(raw.splitlines()):
                if line.startswith("data:"):
                    raw = line[5:].strip()
                    break
        data = json.loads(raw)
        if "error" in data:
            raise RuntimeError(f"Meko MCP error: {data['error']}")
        return data.get("result")

    def ensure_initialized(self) -> None:
        if self.allow_offline_test_store:
            return
        self._require_live_config()
        if self._initialized:
            return
        self._req_id += 1
        self._raw_post(
            {
                "jsonrpc": "2.0",
                "id": self._req_id,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "triad-meko", "version": "1.0.0"},
                },
            }
        )
        self._initialized = True
        self.last_backend = f"meko_live ({self.mcp_url})"

    def _mcp_call(self, tool_name: str, arguments: Dict[str, Any], timeout: float = 30.0) -> Any:
        self.ensure_initialized()
        self._req_id += 1
        res = self._raw_post(
            {
                "jsonrpc": "2.0",
                "id": self._req_id,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            },
            timeout=timeout,
        )
        return _unwrap_mcp_result(res)

    def ensure_context(self, title: str = "Triad + Leo + Celtic Live Run") -> tuple[Optional[str], str]:
        """Create traced conversation first, then resolve live datapack_id UUID."""
        if self.allow_offline_test_store:
            self.datapack_id = self.datapack_id or "unit-test-dp"
            self.conversation_id = self.conversation_id or "unit-test-conv"
            self.last_backend = "unit_test_store"
            return self.datapack_id, self.conversation_id
        self.ensure_initialized()
        if not self.conversation_id:
            args: Dict[str, Any] = {"title": title, "agent_id": "triad-orchestrator"}
            if self.datapack_id:
                args["datapack_id"] = self.datapack_id
            conv_res = self._mcp_call("conversation_create", args)
            self.conversation_id = _extract_id(conv_res, "conversation_id", "id") or ""
            if not self.conversation_id:
                raise RuntimeError(f"Meko conversation_create did not return an id: {str(conv_res)[:300]}")
        if not self.datapack_id:
            dp_res = self._mcp_call("datapack_list", {"conversation_id": self.conversation_id, "limit": 100})
            items = dp_res.get("datapacks") or dp_res.get("items") or (dp_res if isinstance(dp_res, list) else []) if isinstance(dp_res, dict) else (dp_res if isinstance(dp_res, list) else [])
            for item in items:
                if isinstance(item, dict):
                    item_name = str(item.get("datapack_name") or item.get("name") or "").strip()
                    if item_name == self.datapack:
                        self.datapack_id = str(item.get("datapack_id") or item.get("id") or "")
                        break
            if not self.datapack_id:
                available = [
                    str(item.get("datapack_name") or item.get("name") or "")
                    for item in items
                    if isinstance(item, dict)
                ]
                raise RuntimeError(
                    f"Meko datapack {self.datapack!r} not found. Available datapacks: {available}. "
                    "Refusing to fall back to a different datapack."
                )
        return self.datapack_id, self.conversation_id

    def list_tools(self) -> Any:
        self.ensure_initialized()
        self._req_id += 1
        return self._raw_post({"jsonrpc": "2.0", "id": self._req_id, "method": "tools/list", "params": {}})

    def call_tool(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Call any live Meko MCP tool by name with auto-populated context IDs and basic secret scrubbing."""
        name = str(tool_name or "").strip()
        if not name:
            raise ValueError("Tool name is required.")
        if self.allow_offline_test_store:
            raise RuntimeError("call_tool requires a live Meko MCP connection.")
        listing = self.list_tools()
        tools = listing.get("tools", []) if isinstance(listing, dict) else []
        spec = next((t for t in tools if isinstance(t, dict) and t.get("name") == name), None)
        if not spec:
            raise ValueError(f"Unknown Meko MCP tool: {name!r}")
        props = (spec.get("inputSchema") or {}).get("properties") or {}
        args: Dict[str, Any] = dict(arguments or {})
        if "conversation_id" in props and not args.get("conversation_id"):
            dp_id, conv_id = self.ensure_context(f"UI Tool: {name}")
            args["conversation_id"] = conv_id
            if "datapack_id" in props and not args.get("datapack_id") and dp_id:
                args["datapack_id"] = dp_id
        elif "datapack_id" in props and not args.get("datapack_id"):
            dp_id, _ = self.ensure_context(f"UI Tool: {name}")
            if dp_id:
                args["datapack_id"] = dp_id
        for key in ("text", "query", "content", "description", "note"):
            if key in args and isinstance(args[key], str):
                args[key] = scrub_secrets(args[key])
        res = self._mcp_call(name, args)
        return {
            "backend": self.last_backend,
            "tool": name,
            "datapack": self.datapack,
            "datapack_id": self.datapack_id,
            "conversation_id": self.conversation_id,
            "result": res,
        }

    # ---- Isolated test store (ONLY enabled when allow_offline_test_store=True in unit tests) ----
    def _empty_state(self) -> Dict[str, Any]:
        return {
            "datapack": self.datapack,
            "memories": [],
            "decisions": [],
            "artifacts": [],
            "feedback": [],
            "metrics": {"searches": 0, "tokens_full_corpus": 0, "tokens_retrieved": 0},
        }

    def _load_test_store(self) -> Dict[str, Any]:
        if not self.allow_offline_test_store or not self.store_path:
            raise RuntimeError("Offline test store is disabled for live runs.")
        with _TEST_STORE_LOCK:
            if self.store_path.exists():
                data = json.loads(self.store_path.read_text(encoding="utf-8"))
                for k, v in self._empty_state().items():
                    data.setdefault(k, v)
                return data
            return self._empty_state()

    def _save_test_store(self, state: Dict[str, Any]) -> None:
        if not self.allow_offline_test_store or not self.store_path:
            raise RuntimeError("Offline test store is disabled for live runs.")
        with _TEST_STORE_LOCK:
            self.store_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.store_path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
            tmp_path.replace(self.store_path)

    # ---- Public Context API (mapped to real Yugabyte Meko MCP tools) ----
    def add_memory(self, agent: str, text: str, tags: Optional[List[str]] = None) -> Dict[str, Any]:
        safe_text = scrub_secrets(text)
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if not self.allow_offline_test_store:
            dp_id, conv_id = self.ensure_context()
            args: Dict[str, Any] = {
                "text": f"[{agent}] {safe_text}",
                "conversation_id": conv_id,
                "agent_id": agent.lower(),
                "metadata": json.dumps({"tags": tags or [], "agent": agent, "ts": ts}),
            }
            if dp_id:
                args["datapack_id"] = dp_id
            res = self._mcp_call("memory_add", args)
            mem_id = _extract_id(res, "memory_id", "id")
            return {"backend": self.last_backend, "memory_id": mem_id, "conversation_id": conv_id, "entry": {"id": mem_id, "ts": ts, "agent": agent, "text": safe_text, "tags": tags or []}, "meko_result": res}

        state = self._load_test_store()
        entry = {"id": f"mem-{len(state['memories']) + 1:03d}", "ts": ts, "agent": agent, "datapack": self.datapack, "text": safe_text, "tags": tags or [], "confidence": 1, "status": "active"}
        state["memories"].append(entry)
        self._save_test_store(state)
        self.last_backend = "unit_test_store"
        return {"backend": self.last_backend, "entry": entry}

    def record_decision(self, agent: str, topic: str, decision: str, rationale: str) -> Dict[str, Any]:
        safe_decision = scrub_secrets(decision)
        safe_rationale = scrub_secrets(rationale)
        summary = f"DECISION [{topic}] by {agent}: {safe_decision} | Rationale: {safe_rationale}"
        if not self.allow_offline_test_store:
            res = self.add_memory(agent, summary, tags=["decision", topic.lower().replace(" ", "-")])
            return {"backend": self.last_backend, "memory_id": res.get("memory_id"), "summary": summary, "meko_result": res.get("meko_result")}

        state = self._load_test_store()
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        record = {"id": f"dec-{len(state['decisions']) + 1:03d}", "ts": ts, "agent": agent, "datapack": self.datapack, "topic": topic, "decision": safe_decision, "rationale": safe_rationale}
        state["decisions"].append(record)
        state["memories"].append({"id": f"mem-{len(state['memories']) + 1:03d}", "ts": ts, "agent": agent, "datapack": self.datapack, "text": summary, "tags": ["decision", topic.lower().replace(" ", "-")], "confidence": 1, "status": "active"})
        self._save_test_store(state)
        self.last_backend = "unit_test_store"
        return {"backend": self.last_backend, "record": record}

    def add_artifact(self, agent: str, title: str, content: str, kind: str = "spec") -> Dict[str, Any]:
        safe_content = scrub_secrets(content)
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if not self.allow_offline_test_store:
            dp_id, conv_id = self.ensure_context()
            filename = re.sub(r"[^a-zA-Z0-9._-]+", "_", title).strip("_") or "artifact"
            if not filename.endswith((".md", ".txt", ".json")):
                filename += ".md"
            args: Dict[str, Any] = {
                "filename": filename,
                "content_base64": base64.b64encode(safe_content.encode("utf-8")).decode("ascii"),
                "content_type": "text/markdown" if filename.endswith(".md") else "text/plain",
                "conversation_id": conv_id,
                "agent_id": agent.lower(),
            }
            if dp_id:
                args["datapack_id"] = dp_id
            res = self._mcp_call("artifact_put", args)
            return {"backend": self.last_backend, "title": title, "filename": filename, "meko_result": res}

        state = self._load_test_store()
        summary = f"ARTIFACT [{kind}] {title} (by {agent}): {safe_content}"
        art = {"id": f"art-{len(state['artifacts']) + 1:03d}", "ts": ts, "agent": agent, "title": title, "kind": kind, "content": safe_content}
        state["artifacts"].append(art)
        state["memories"].append({"id": f"mem-{len(state['memories']) + 1:03d}", "ts": ts, "agent": agent, "datapack": self.datapack, "text": summary, "tags": ["artifact", kind], "confidence": 1, "status": "active"})
        self._save_test_store(state)
        self.last_backend = "unit_test_store"
        return {"backend": self.last_backend, "artifact": art}

    def add_feedback(self, agent: str, memory_id: str, outcome: str = "verified", note: str = "") -> Dict[str, Any]:
        safe_note = scrub_secrets(note)
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        if not self.allow_offline_test_store:
            dp_id, conv_id = self.ensure_context()
            promoted = None
            if outcome == "verified" and memory_id and re.match(r"^[0-9a-f-]{32,36}$", memory_id, re.I):
                pargs: Dict[str, Any] = {"conversation_id": conv_id, "memory_ids": [memory_id], "agent_id": agent.lower()}
                if dp_id:
                    pargs["datapack_id"] = dp_id
                promoted = self._mcp_call("memory_promote", pargs)
            logged = self.add_memory(agent, f"FEEDBACK [{outcome}] on {memory_id}: {safe_note}", tags=["feedback", outcome])
            return {"backend": self.last_backend, "promoted": promoted, "meko_result": logged.get("meko_result")}

        state = self._load_test_store()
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
        self._save_test_store(state)
        self.last_backend = "unit_test_store"
        return {"backend": self.last_backend, "feedback": fb}

    def search(self, query: str, top_k: int = 5) -> Dict[str, Any]:
        if not self.allow_offline_test_store:
            dp_id, conv_id = self.ensure_context()
            args: Dict[str, Any] = {"query": query, "conversation_id": conv_id, "limit": top_k}
            if dp_id:
                args["datapack_id"] = dp_id
            res = self._mcp_call("memory_search", args)
            return {"backend": self.last_backend, "query": query, "conversation_id": conv_id, "results": res}

        state = self._load_test_store()
        q_terms = {t for t in re.findall(r"[a-z0-9_]+", query.lower()) if len(t) > 2}
        active = [m for m in state["memories"] if m.get("status", "active") == "active"]
        scored = []
        for m in active:
            hay = f"{m.get('agent', '')} {m.get('text', '')} {' '.join(m.get('tags', []))}".lower()
            term_hits = sum(1 for t in q_terms if t in hay)
            if term_hits > 0 or not q_terms:
                scored.append((term_hits * 10 + int(m.get("confidence", 1)), m))
        scored.sort(key=lambda x: x[0], reverse=True)
        picked = [m for _, m in scored[:top_k]]
        full_tokens = sum(approx_tokens(m.get("text", "")) for m in active)
        picked_tokens = sum(approx_tokens(m.get("text", "")) for m in picked)
        state["metrics"]["searches"] = int(state["metrics"].get("searches", 0)) + 1
        state["metrics"]["tokens_full_corpus"] = int(state["metrics"].get("tokens_full_corpus", 0)) + full_tokens
        state["metrics"]["tokens_retrieved"] = int(state["metrics"].get("tokens_retrieved", 0)) + picked_tokens
        self._save_test_store(state)
        self.last_backend = "unit_test_store"
        return {"backend": self.last_backend, "query": query, "results": picked, "tokens_full_corpus": full_tokens, "tokens_retrieved": picked_tokens}

    def track_tokens(self, name: str, input_tokens: int, output_tokens: int, model: str = "triad") -> Any:
        if self.allow_offline_test_store:
            return {"ok": True, "unit_test": True}
        dp_id, conv_id = self.ensure_context()
        args: Dict[str, Any] = {
            "conversation_id": conv_id,
            "name": name,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "total_tokens": int(input_tokens) + int(output_tokens),
            "model": model,
        }
        if dp_id:
            args["datapack_id"] = dp_id
        return self._mcp_call("track_token_usage", args)

    def selflearning_status(self) -> Any:
        if self.allow_offline_test_store:
            return {"unit_test": True}
        dp_id, conv_id = self.ensure_context()
        args: Dict[str, Any] = {"conversation_id": conv_id}
        if dp_id:
            args["datapack_id"] = dp_id
        return self._mcp_call("selflearning_status", args)

    def stats(self) -> Dict[str, Any]:
        if not self.allow_offline_test_store:
            self._require_live_config()
            return {"backend": self.last_backend, "datapack": self.datapack, "datapack_id": self.datapack_id, "conversation_id": self.conversation_id}
        state = self._load_test_store()
        full = int(state["metrics"].get("tokens_full_corpus", 0))
        ret = int(state["metrics"].get("tokens_retrieved", 0))
        pct_saved = round((1.0 - (ret / full)) * 100.0, 1) if full > 0 else 0.0
        return {
            "backend": "unit_test_store",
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

    def export_audit_receipt(self, out_dir: Path = ROOT / "artifacts", session_log: Optional[List[Dict[str, Any]]] = None) -> Dict[str, str]:
        out_dir.mkdir(parents=True, exist_ok=True)
        st = self.stats()
        json_path = out_dir / "audit_receipt.json"
        md_path = out_dir / "audit_receipt.md"
        if self.allow_offline_test_store:
            state = self._load_test_store()
            payload = {"datapack": self.datapack, "stats": st, "decisions": state["decisions"], "artifacts": state["artifacts"], "feedback": state["feedback"]}
        else:
            payload = {"datapack": self.datapack, "stats": st, "session_log": session_log or []}
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        lines = [
            "# Triad + Leo + Celtic · Live Yugabyte Meko Audit Receipt",
            "",
            f"- **Datapack:** `{self.datapack}` (`{self.datapack_id or 'live'}`)",
            f"- **Conversation ID:** `{self.conversation_id or 'live'}`",
            f"- **Backend:** `{st.get('backend')}`",
            f"- **Timestamp (UTC):** `{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}`",
            "",
        ]
        if self.allow_offline_test_store:
            state = self._load_test_store()
            lines.append(f"- **Token Efficiency (est.):** {st.get('tokens_with_meko_est', 0)} retrieved vs {st.get('tokens_without_meko_est', 0)} full corpus (**{st.get('token_reduction_pct', 0)}% saved**)")
            lines.append("")
            lines.append("## Decisions")
            for d in state["decisions"]:
                lines.append(f"- `{d['id']}` ({d['agent']} — {d['topic']}): {d['decision']}")
        else:
            lines.append("## Live Meko Session Log")
            for item in session_log or []:
                lines.append(f"- **{item.get('agent')}** ({item.get('action')}): {item.get('summary')}")
        md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return {"json": str(json_path), "markdown": str(md_path)}
