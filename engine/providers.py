"""providers.py — TriadCLI model provider router with strict system-prompt pass-through.

Supports:
  - Direct OpenAI-compatible APIs (e.g. grok3mini_xai_direct -> https://api.x.ai/v1)
  - Local GGUF models via llama-server --jinja sidecar on 127.0.0.1 (no Jan AI in the middle)
  - Optional Jan AI fallback (disabled by default)

Never hardcodes or prints API keys, tokens, or Authorization headers.
Never modifies, strips, replaces, or prepends over the system/identity prompt.
"""
from __future__ import annotations

import argparse
import atexit
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config" / "providers.json"
RESERVED_PORTS = {1337, 8000, 8010, 8095, 8096, 8787, 11434}

_active_sidecars: Dict[str, subprocess.Popen[bytes]] = {}


def _shutdown_all_sidecars() -> None:
    for name, proc in list(_active_sidecars.items()):
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            pass
        finally:
            _active_sidecars.pop(name, None)


atexit.register(_shutdown_all_sidecars)


def load_config(config_path: Path = DEFAULT_CONFIG_PATH) -> Dict[str, Any]:
    return json.loads(Path(config_path).read_text(encoding="utf-8"))


def list_providers(config_path: Path = DEFAULT_CONFIG_PATH, include_disabled: bool = True) -> List[Dict[str, Any]]:
    cfg = load_config(config_path)
    items: List[Dict[str, Any]] = []
    for key, p in (cfg.get("providers") or {}).items():
        if not include_disabled and not p.get("enabled", True):
            continue
        items.append({"id": key, **p})
    return items


def resolve_provider(name_or_id: str, config_path: Path = DEFAULT_CONFIG_PATH) -> Tuple[str, Dict[str, Any]]:
    """Resolve a provider by config key or display_name (case-insensitive)."""
    cfg = load_config(config_path)
    providers = cfg.get("providers") or {}
    query = (name_or_id or cfg.get("default_provider") or "").strip()
    if query in providers:
        return query, providers[query]
    qlow = query.lower()
    for key, p in providers.items():
        if key.lower() == qlow or str(p.get("display_name") or "").strip().lower() == qlow:
            return key, p
    raise KeyError(f"Unknown provider: {query!r}. Available: {list(providers.keys())}")


def load_identity_prompt(provider: Dict[str, Any], override_text: Optional[str] = None) -> str:
    """Return the exact identity/system prompt unchanged, without modifying or stripping it."""
    if override_text is not None:
        return override_text
    raw_path = str(provider.get("identity_prompt_path") or "").strip()
    if not raw_path or raw_path.startswith("[PLACEHOLDER"):
        return ""
    p = Path(raw_path)
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        raise FileNotFoundError(f"identity_prompt_path not found: {p}")
    return p.read_text(encoding="utf-8")


def build_messages(
    user_message: str,
    system_prompt: Optional[str] = None,
    extra_messages: Optional[List[Dict[str, str]]] = None,
) -> List[Dict[str, str]]:
    """Construct chat messages with the system prompt passed through verbatim as message #0."""
    msgs: List[Dict[str, str]] = []
    if system_prompt:
        msgs.append({"role": "system", "content": system_prompt})
    if extra_messages:
        for m in extra_messages:
            if m.get("role") == "system" and system_prompt:
                continue
            msgs.append({"role": str(m["role"]), "content": str(m["content"])})
    msgs.append({"role": "user", "content": user_message})
    return msgs


def _health_ok(base_url: str, timeout: float = 2.0) -> bool:
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    for path in ("/health", "/v1/models"):
        try:
            with urllib.request.urlopen(f"{root}{path}", timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    return True
        except Exception:
            continue
    return False


def ensure_local_sidecar(provider_id: str, provider: Dict[str, Any], wait_seconds: float = 180.0) -> str:
    """Start llama-server --jinja on 127.0.0.1 if not already running; reuse if up."""
    base_url = str(provider.get("base_url") or f"http://127.0.0.1:{provider['port']}/v1").rstrip("/")
    host = str(provider.get("host") or "127.0.0.1")
    port = int(provider.get("port") or 8081)
    if host != "127.0.0.1":
        raise ValueError("Local GGUF sidecar must bind to 127.0.0.1 only.")
    if port in RESERVED_PORTS:
        raise ValueError(f"Sidecar port {port} conflicts with reserved port set {sorted(RESERVED_PORTS)}.")

    if _health_ok(base_url, timeout=1.5):
        return base_url

    if not provider.get("auto_start", True):
        raise RuntimeError(f"Sidecar for {provider_id} is not running and auto_start=false.")

    runtime_path = Path(str(provider.get("runtime_path") or ""))
    model_path = Path(str(provider.get("model_path") or ""))
    if not runtime_path.exists():
        raise FileNotFoundError(f"llama-server executable not found: {runtime_path}")
    if not model_path.exists():
        raise FileNotFoundError(f"GGUF model file not found: {model_path}")

    cmd = [
        str(runtime_path),
        "--host", "127.0.0.1",
        "--port", str(port),
        "-m", str(model_path),
        "-c", str(int(provider.get("context_size") or 2048)),
        "-t", str(int(provider.get("threads") or 2)),
        "-ngl", str(int(provider.get("gpu_layers") or 0)),
    ]
    if provider.get("use_model_chat_template", True):
        cmd.append("--jinja")

    proc = subprocess.Popen(
        cmd,
        cwd=str(runtime_path.parent),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    _active_sidecars[provider_id] = proc

    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        if proc.poll() is not None:
            _active_sidecars.pop(provider_id, None)
            raise RuntimeError(f"llama-server exited early with code {proc.returncode}")
        if _health_ok(base_url, timeout=1.5):
            return base_url
        time.sleep(1.0)

    raise TimeoutError(f"llama-server did not become healthy at {base_url} within {wait_seconds}s.")


def stop_sidecar(provider_id: str) -> bool:
    proc = _active_sidecars.pop(provider_id, None)
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        return True
    return False


def chat_completion(
    provider_name: str,
    user_message: str,
    *,
    system_prompt: Optional[str] = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    temperature: float = 0.7,
    max_tokens: int = 256,
    timeout: float = 120.0,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Send a chat completion request with exact system_prompt pass-through."""
    pid, provider = resolve_provider(provider_name, config_path)
    if not provider.get("enabled", True):
        raise RuntimeError(f"Provider {pid!r} is disabled in config.")

    final_system = load_identity_prompt(provider, override_text=system_prompt)
    messages = build_messages(user_message, system_prompt=final_system)
    ptype = str(provider.get("type") or "")
    base_url = str(provider.get("base_url") or "").rstrip("/")

    payload: Dict[str, Any] = {
        "model": provider.get("model") or Path(str(provider.get("model_path") or "local-gguf")).stem,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    if dry_run:
        return {
            "dry_run": True,
            "provider_id": pid,
            "display_name": provider.get("display_name"),
            "type": ptype,
            "base_url": base_url,
            "system_prompt_mode": provider.get("system_prompt_mode"),
            "system_message_sent": messages[0]["content"] if messages and messages[0]["role"] == "system" else "",
            "payload": payload,
        }

    headers = {"Content-Type": "application/json"}
    if ptype == "local_gguf":
        base_url = ensure_local_sidecar(pid, provider)
    else:
        api_key_env = str(provider.get("api_key_env") or "").strip()
        if api_key_env:
            api_key = os.environ.get(api_key_env, "").strip()
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            elif "x.ai" in base_url:
                raise RuntimeError(f"Environment variable {api_key_env} is not set.")

    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    content = ""
    choices = data.get("choices") or []
    if choices:
        content = str((choices[0].get("message") or {}).get("content") or "")

    return {
        "provider_id": pid,
        "display_name": provider.get("display_name"),
        "type": ptype,
        "base_url": base_url,
        "model": data.get("model") or payload["model"],
        "system_message_sent": messages[0]["content"] if messages and messages[0]["role"] == "system" else "",
        "reply": content,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="TriadCLI model provider CLI")
    ap.add_argument("--list", action="store_true", help="List configured providers")
    ap.add_argument("--provider", default="", help="Provider id or display_name (e.g. 'Grok 3 Mini')")
    ap.add_argument("--system", default=None, help="Explicit system/identity prompt text")
    ap.add_argument("--prompt", default="Say hello in one short sentence.", help="User message")
    ap.add_argument("--max-tokens", type=int, default=64, help="Max completion tokens")
    ap.add_argument("--dry-run", action="store_true", help="Print payload & system message without calling API")
    args = ap.parse_args()

    if args.list:
        for p in list_providers(include_disabled=True):
            env_name = p.get("api_key_env") or ""
            key_state = f"env={env_name}({'SET' if env_name and os.environ.get(env_name) else 'UNSET'})" if env_name else "local"
            print(f"{p['id']:24s} enabled={str(p.get('enabled', True)):5s} type={p.get('type'):18s} name={p.get('display_name')!r} {key_state}")
        return 0

    res = chat_completion(
        args.provider,
        args.prompt,
        system_prompt=args.system,
        max_tokens=args.max_tokens,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
