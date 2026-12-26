"""voicebox_bridge.py — MIT-compatible integration with Jamie Pine's local Voicebox (:17493).

See THIRD_PARTY_NOTICES.md for the full Voicebox MIT License notice.
Provides:
  - Live health, profiles, MCP binding counts, and loaded model status
  - UUID-safe lookup (preserves legacy trailing spaces like 'Evening ')
  - Speech generation + polling + audio bytes fetch for in-browser playback
  - Exact 30.000s (720,000 frame @ 24kHz mono 16-bit PCM) WAV normalization helper
"""
from __future__ import annotations

import hashlib
import array
import json
import os
import struct
import time
import urllib.request
import wave
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from meko_context import scrub_secrets

ROOT = Path(__file__).resolve().parent
VOICE_CACHE_DIR = ROOT / "artifacts" / "voice_cache"
VOICEBOX_URL = os.environ.get("VOICEBOX_URL", "http://127.0.0.1:17493").strip().rstrip("/")
TARGET_RATE = 24000
TARGET_FRAMES = TARGET_RATE * 30  # exact 30.000s


def _cache_key(agent_name: str, text: str) -> str:
    norm = f"{agent_name.strip().lower()}|{' '.join(str(text or '').strip().lower().split())}"
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def get_cached_audio_path(cache_id: str) -> Path:
    safe = Path(str(cache_id or "")).name
    if not safe.endswith(".wav"):
        safe += ".wav"
    p = (VOICE_CACHE_DIR / safe).resolve()
    if p.parent != VOICE_CACHE_DIR.resolve() or not p.exists():
        raise FileNotFoundError(f"Cached voice clip not found: {safe}")
    return p


def _short_spoken(text: str, max_chars: int = 140) -> str:
    clean = " ".join(scrub_secrets(str(text or "")).split())
    if len(clean) <= max_chars:
        return clean
    # Trim cleanly at the end of the first sentence if possible
    for sep in (". ", "! ", "? "):
        idx = clean.find(sep)
        if 18 <= idx <= max_chars:
            return clean[: idx + 1]
    cut = clean[:max_chars].rsplit(" ", 1)[0].rstrip(",;:")
    return (cut or clean[:max_chars]).rstrip(".") + "."


def status(base_url: str = VOICEBOX_URL) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "url": base_url,
        "up": False,
        "loaded_models": [],
        "profiles": [],
        "bindings_count": 0,
        "null_bindings": 0,
    }
    try:
        h = json.loads(urllib.request.urlopen(f"{base_url}/health", timeout=3).read().decode("utf-8"))
        out["up"] = h.get("status") == "healthy"
        profs = json.loads(urllib.request.urlopen(f"{base_url}/profiles", timeout=3).read().decode("utf-8"))
        out["profiles"] = [{"name": p.get("name"), "id": p.get("id")} for p in profs]
        binds = json.loads(urllib.request.urlopen(f"{base_url}/mcp/bindings", timeout=3).read().decode("utf-8"))
        items = binds.get("items", binds) if isinstance(binds, dict) else binds
        out["bindings_count"] = len(items)
        out["null_bindings"] = sum(1 for b in items if not b.get("profile_id"))
        ms = json.loads(urllib.request.urlopen(f"{base_url}/models/status", timeout=3).read().decode("utf-8"))
        out["loaded_models"] = [m.get("model_name") for m in (ms.get("models") or []) if m.get("loaded")]
    except Exception as e:
        out["error"] = str(e)[:180]
    return out


def resolve_profile(agent_name: str, client_id: str = "", base_url: str = VOICEBOX_URL) -> Tuple[str, str]:
    profs = json.loads(urllib.request.urlopen(f"{base_url}/profiles", timeout=4).read().decode("utf-8"))
    targets = {agent_name.strip().lower()}
    if client_id:
        targets.add(client_id.strip().lower())
    for p in profs:
        if (p.get("name") or "").strip().lower() in targets:
            return str(p["id"]), str(p["name"])
    raise RuntimeError(f"No Voicebox profile found matching {agent_name!r}")


def generate_speech(
    agent_name: str,
    text: str,
    client_id: str = "",
    *,
    base_url: str = VOICEBOX_URL,
    wait: bool = False,
    timeout_s: float = 120.0,
    retries: int = 2,
    backoff_s: float = 0.7,
    use_cache: bool = True,
    max_chars: int = 140,
) -> Dict[str, Any]:
    clean_text = _short_spoken(text, max_chars=max_chars)
    ck = _cache_key(agent_name, clean_text)
    cached_file = VOICE_CACHE_DIR / f"{ck}.wav"
    if use_cache and cached_file.exists() and cached_file.stat().st_size > 1000:
        return {
            "ok": True,
            "agent": agent_name,
            "profile": agent_name,
            "generation_id": f"cache_{ck}",
            "status": "completed",
            "cached": True,
            "text": clean_text,
            "audio_url": f"/api/voicebox/cache/{ck}.wav",
        }
    pid, exact_name = resolve_profile(agent_name, client_id=client_id, base_url=base_url)
    cid = client_id or exact_name.strip()
    engine = os.environ.get("VOICEBOX_ENGINE", "chatterbox_turbo").strip() or "chatterbox_turbo"
    payload = {
        "profile_id": pid,
        "text": clean_text,
        "language": "en",
        "engine": engine,
    }
    last_err = ""
    data: Dict[str, Any] = {}
    for attempt in range(1, max(1, retries + 1) + 1):
        try:
            req = urllib.request.Request(
                f"{base_url}/generate",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Voicebox-Client-Id": cid},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            last_err = ""
            break
        except Exception as e:
            last_err = str(e)[:220]
            if attempt < max(1, retries + 1):
                time.sleep(backoff_s * attempt)
    if last_err:
        return {
            "ok": False,
            "agent": agent_name,
            "profile": exact_name,
            "profile_id": pid,
            "engine": engine,
            "status": "failed",
            "error": f"Voicebox /generate failed after {max(1, retries + 1)} attempt(s): {last_err}",
        }
    gid = str(data.get("id") or "")
    st = str(data.get("status") or "generating")
    duration = None
    gen_error = None
    if wait and gid:
        t0 = time.time()
        while time.time() - t0 < timeout_s:
            row = json.loads(urllib.request.urlopen(f"{base_url}/history/{gid}", timeout=5).read().decode("utf-8"))
            st = str(row.get("status") or st).lower()
            duration = row.get("duration")
            gen_error = row.get("error")
            if st in ("completed", "complete", "done", "ready", "failed", "error"):
                break
            time.sleep(0.5)
    if wait and gid and st in ("completed", "complete", "done", "ready"):
        try:
            audio, _ct = fetch_audio_bytes(gid, base_url=base_url)
            if audio[:4] == b"RIFF" and use_cache:
                VOICE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                cached_file.write_bytes(audio)
        except Exception:
            pass
    return {
        "ok": st not in ("failed", "error"),
        "agent": agent_name,
        "profile": exact_name,
        "profile_id": pid,
        "engine": engine,
        "generation_id": gid,
        "status": st,
        "cached": False,
        "duration": duration,
        "text": clean_text,
        "error": gen_error,
        "audio_url": f"/api/voicebox/audio/{gid}" if gid else None,
    }


def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "speech.webm",
    content_type: str = "audio/webm",
    *,
    language: str = "en",
    model: str = "base",
    base_url: str = VOICEBOX_URL,
    timeout_s: float = 90.0,
) -> Dict[str, Any]:
    """Send recorded audio bytes to Voicebox local /transcribe (Whisper)."""
    if not audio_bytes:
        raise ValueError("Empty audio recording.")
    boundary = f"----TriadVB{int(time.time() * 1000)}"
    parts: list[bytes] = []
    for k, v in (("language", language), ("model", model)):
        if v:
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
            )
    parts.append(
        (
            f"--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
        + audio_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{base_url}/transcribe",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return {"ok": True, "text": str(data.get("text") or "").strip(), "raw": data}


def fetch_audio_bytes(gen_id: str, base_url: str = VOICEBOX_URL) -> Tuple[bytes, str]:
    with urllib.request.urlopen(f"{base_url}/audio/{gen_id}", timeout=20) as resp:
        ctype = resp.headers.get("Content-Type") or "audio/wav"
        return resp.read(), ctype


def normalize_wav_exact_30s(src_path: Path, dst_path: Path) -> Dict[str, Any]:
    """Convert PCM WAV (16/32-bit int or 32-bit float) to exact 30.000s 24kHz mono 16-bit PCM."""
    raw = Path(src_path).read_bytes()
    pos = 12
    fmt = None
    data = None
    while pos + 8 <= len(raw):
        cid = raw[pos : pos + 4]
        csz = struct.unpack_from("<I", raw, pos + 4)[0]
        body = raw[pos + 8 : pos + 8 + csz]
        if cid == b"fmt ":
            fmt = struct.unpack_from("<HHIIHH", body, 0)
        elif cid == b"data":
            data = body
        pos += 8 + csz + (csz & 1)
    if not fmt or data is None:
        raise ValueError(f"Invalid WAV file: {src_path}")
    tag, ch, src_rate, _br, _ba, bits = fmt
    if tag == 1 and bits == 16:
        floats = [v / 32768.0 for v in struct.unpack(f"<{len(data)//2}h", data[: (len(data) // 2) * 2])]
    elif tag == 1 and bits == 32:
        floats = [v / 2147483648.0 for v in struct.unpack(f"<{len(data)//4}i", data[: (len(data) // 4) * 4])]
    elif tag == 3 and bits == 32:
        floats = list(struct.unpack(f"<{len(data)//4}f", data[: (len(data) // 4) * 4]))
    else:
        raise ValueError(f"Unsupported WAV format {fmt}")
    mono = [sum(floats[i : i + ch]) / ch for i in range(0, len(floats) - (len(floats) % ch), ch)] if ch > 1 else floats
    orig_sec = len(mono) / float(src_rate)
    # Resample to 24kHz
    n_dst = max(1, int(round(len(mono) * TARGET_RATE / src_rate)))
    m24 = [
        mono[int(i * (len(mono) - 1) / max(1, n_dst - 1))]
        if n_dst == 1
        else mono[int(p)] * (1.0 - (p - int(p))) + mono[min(int(p) + 1, len(mono) - 1)] * (p - int(p))
        for i in range(n_dst)
        for p in (i * (len(mono) - 1) / max(1, n_dst - 1),)
    ]
    n_fade = min(len(m24), int(TARGET_RATE * 0.08))
    if len(m24) >= TARGET_FRAMES:
        out = m24[:TARGET_FRAMES]
        action = "trimmed"
    else:
        out = list(m24)
        for i in range(n_fade):
            idx = len(out) - n_fade + i
            out[idx] *= 1.0 - i / max(1, n_fade - 1)
        out.extend([0.0] * (TARGET_FRAMES - len(out)))
        action = "padded"
    pcm = array.array("h", [int(max(-32768, min(32767, round(v * 32767.0)))) for v in out])
    dst_path = Path(dst_path)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TARGET_RATE)
        w.writeframes(pcm.tobytes())
    return {"action": action, "orig_sec": round(orig_sec, 3), "final_sec": 30.0, "frames": TARGET_FRAMES, "path": str(dst_path)}
