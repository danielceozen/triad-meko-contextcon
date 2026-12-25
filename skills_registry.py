"""skills_registry.py — Unified Agent Skills & Tool Catalog (Triad + Leo + Celtic + Meko + Voicebox)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent

BUILTIN_SKILLS: List[Dict[str, str]] = [
    {"id": "adaptive-chameleon", "owner": "All", "summary": "Automatically read any task's nature, stakes, and environment and adapt tone, strategy, and tooling on the fly — prepared, on point, and tough under pressure."},
    {"id": "meko-shared-memory", "owner": "All", "summary": "Search Meko before planning; store decisions, artifacts, and token metrics inside one traced conversation."},
    {"id": "meko-self-learning", "owner": "Leo", "summary": "Promote verified fixes (memory_promote) and inspect selflearning_status / shortfalls after real runs."},
    {"id": "verbatim-system-prompt", "owner": "Celtic", "summary": "Send role=system unchanged as message #0; bypass prompt-stripping proxies."},
    {"id": "secret-scrubber-gate", "owner": "Ara", "summary": "Redact API keys (mko_tkn_, xai-, gsk_, sk-) and DB URIs before any context is saved or shared."},
    {"id": "atoms-parallel-swarm", "owner": "Atom", "summary": "Fan out planning, code, governance, sandbox verification, and review concurrently via ThreadPoolExecutor."},
    {"id": "isolated-code-sandbox", "owner": "Leo", "summary": "Execute Python tests in an isolated tempdir with scrubbed env vars and hard timeouts."},
    {"id": "quantum-2qubit-sim", "owner": "Atom", "summary": "Run real complex-amplitude 2-qubit statevector circuits (H, X, CNOT) for educational testing."},
    {"id": "voicebox-exact-30s", "owner": "All", "summary": "Integrate MIT-licensed Jamie Pine Voicebox via HTTP/MCP with exact 30.000s 24kHz mono PCM clones & UUID bindings."},
    {"id": "browser-safe-preview", "owner": "Ara", "summary": "Validate URLs and inspect web pages inside the built-in preview panel without bypassing auth or leaking tokens."},
    {"id": "evidence-audit-receipts", "owner": "Ara", "summary": "Export Markdown + JSON audit receipts with real Meko conversation/datapack UUIDs."},
]

# Clean, public-safe catalog of the Twins 42+ local modular tool categories (zero private code/data leaked!)
TWINS_TOOL_CATALOG: List[str] = [
    "affect", "agency", "alive_sense", "browser_agency", "cloudflare_sites", "coding_agent",
    "command_authority", "computer_use_agents", "craft_knowledge", "creative_generation",
    "emotion_core", "family_continuity", "family_os", "family_room", "file_agency",
    "freight_capabilities", "gemini_browser", "grant_agent", "hypno_generator",
    "integrated_stack", "invention_generator", "inventions_library", "knowledge_registry",
    "local_knowledge", "local_studio", "local_voice_pipeline", "media_generation",
    "oracle_desk", "persona_director", "safe_cache_tidy", "self_edit", "setup_30s_voices",
    "sol_rue_engine", "stock_intel", "talking_stick", "truth_guard", "unfinished_inbox",
    "upgrade_lab", "voice_status", "voicebox_easy", "world_bridge", "atoms_swarm",
]


def load_catalog() -> Dict[str, Any]:
    return {
        "skills_count": len(BUILTIN_SKILLS),
        "skills": BUILTIN_SKILLS,
        "twins_tools_count": len(TWINS_TOOL_CATALOG),
        "twins_tools": TWINS_TOOL_CATALOG,
    }
