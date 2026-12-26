"""mongo_memory.py — Optional read-only recall against Daniel's twinsdg MongoDB memories.

Strictly read-only (zero writes, zero deletions). Reads MONGO_URI from local environment ONLY
(never hardcoded, never logged, never committed). Scrubs secrets before returning snippets.
If MONGO_URI or pymongo is unavailable, returns an honest empty status with zero silent faking.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List

from meko_context import scrub_secrets

_STOPWORDS = {"the", "and", "for", "that", "this", "with", "you", "your", "are", "was", "have", "has", "not", "but", "can", "just", "from", "what", "when", "where", "how", "why", "hey", "ever", "into", "about", "like", "know", "really", "very"}
_NSFW_GUARD_RE = re.compile(r"\b(cock|pussy|dick|wetter|sucking|cum|orgasm|naked|horny|blowjob|sex|boobs|tits|clit)\b", re.IGNORECASE)


def status() -> Dict[str, Any]:
    uri = os.environ.get("MONGO_URI", "").strip()
    if not uri:
        return {"configured": False, "up": False, "count": 0, "note": "MONGO_URI unset"}
    try:
        import pymongo  # type: ignore
    except ImportError:
        return {"configured": True, "up": False, "count": 0, "note": "pymongo not installed"}
    try:
        cl = pymongo.MongoClient(uri, serverSelectionTimeoutMS=4000)
        col = cl["twinsdg"]["memories"]
        cnt = col.estimated_document_count()
        cl.close()
        return {"configured": True, "up": True, "count": int(cnt), "db": "twinsdg"}
    except Exception as e:
        return {"configured": True, "up": False, "count": 0, "note": scrub_secrets(str(e))[:120]}


def search_memories(agent_key: str, query: str, limit: int = 3) -> List[str]:
    """Read-only search of twinsdg.memories prioritizing agent_id + query keywords."""
    uri = os.environ.get("MONGO_URI", "").strip()
    if not uri:
        return []
    try:
        import pymongo  # type: ignore
    except ImportError:
        return []

    key = (agent_key or "").strip().lower()
    terms = [t for t in re.findall(r"[a-zA-Z0-9']{3,}", (query or "").lower()) if t not in _STOPWORDS][:6]

    try:
        cl = pymongo.MongoClient(uri, serverSelectionTimeoutMS=4000)
        try:
            col = cl["twinsdg"]["memories"]
            agent_filter: Dict[str, Any] = {}
            if key:
                agent_filter["agent_id"] = {"$regex": f"^{re.escape(key)}$", "$options": "i"}

            docs: List[Dict[str, Any]] = []
            if terms:
                regex = "|".join(re.escape(t) for t in terms)
                q = {**agent_filter, "content": {"$regex": regex, "$options": "i"}}
                docs = list(col.find(q, {"content": 1, "agent_id": 1, "importance": 1, "created_at": 1}).sort([("importance", -1), ("created_at", -1)]).limit(limit))
            if not docs:
                # Fallback: top important recent memories for this agent
                docs = list(col.find(agent_filter, {"content": 1, "agent_id": 1, "importance": 1, "created_at": 1}).sort([("importance", -1), ("created_at", -1)]).limit(limit))
            if not docs and agent_filter:
                docs = list(col.find({}, {"content": 1, "agent_id": 1, "importance": 1, "created_at": 1}).sort([("importance", -1), ("created_at", -1)]).limit(limit))

            demo_safe = os.environ.get("MONGO_DEMO_SAFE", "1").strip().lower() not in ("0", "false", "no")
            out: List[str] = []
            for d in docs:
                content = " ".join(scrub_secrets(str(d.get("content") or "")).split())
                if demo_safe and _NSFW_GUARD_RE.search(content):
                    continue
                if content:
                    out.append(content[:190] + ("..." if len(content) > 190 else ""))
            return out
        finally:
            cl.close()
    except Exception:
        return []
