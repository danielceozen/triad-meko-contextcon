#!/usr/bin/env python3
"""record_demo.py — Real Automated HD Demo Recorder & Voice Mixer for ContextCon.

Drives the REAL live Triad Studio v3.1 app (http://127.0.0.1:8088) with Playwright,
smoothly typing every prompt like a human, clicking real buttons, capturing exact
timestamps of every agent voice clip, and using bundled ffmpeg (imageio-ffmpeg)
to produce a crisp, judge-ready 1280x720 MP4 with ALL real cloned voices mixed in.

Usage:
  python record_demo.py

Outputs:
  - artifacts/demo_video/Triad_ContextCon_Demo.mp4  (HD video + real squad voices)
  - artifacts/demo_video/VOICEOVER_TIMECODES.txt    (exact timestamps for iPhone VO)
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "artifacts" / "demo_video"
APP_URL = "http://127.0.0.1:8088"
CACHE_DIR = ROOT / "artifacts" / "voice_cache"


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _download_audio(audio_url: str, dst: Path) -> Path:
    full = audio_url if audio_url.startswith("http") else f"{APP_URL}{audio_url}"
    data = urllib.request.urlopen(full, timeout=30).read()
    dst.write_bytes(data)
    return dst


def _human_type(page, selector: str, text: str, delay_ms: int = 38) -> None:
    loc = page.locator(selector)
    loc.click()
    loc.fill("")
    loc.type(text, delay=delay_ms)


def _wait_card_count(page, min_count: int, timeout_s: float = 45.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        cnt = page.locator("#missionFeed .msg").count()
        if cnt >= min_count:
            return
        time.sleep(0.3)


def _wait_no_running(page, timeout_s: float = 65.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        txt = page.locator("#missionFeed").inner_text()
        if "THINKING" not in txt and "RUNNING" not in txt:
            return
        time.sleep(0.4)


def _fetch_headcount_wavs() -> List[Tuple[str, str, Path, float]]:
    req = urllib.request.Request(f"{APP_URL}/api/headcount", method="POST")
    hc = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
    out: List[Tuple[str, str, Path, float]] = []
    for ev in hc.get("voice_events", []):
        body = json.dumps({"agent": ev["agent"], "text": ev["text"], "wait": True}).encode("utf-8")
        sreq = urllib.request.Request(
            f"{APP_URL}/api/speak",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        res = json.loads(urllib.request.urlopen(sreq, timeout=150).read().decode("utf-8"))
        if res.get("ok") and res.get("audio_url"):
            wav = OUT_DIR / f"clip_hc_{ev['agent']}.wav"
            _download_audio(res["audio_url"], wav)
            out.append((ev["display_name"], ev["text"], wav, _wav_duration(wav)))
    return out


def _render_voice_clip(agent: str, text: str, name: str) -> Tuple[Path, float] | None:
    try:
        body = json.dumps({"agent": agent, "text": text, "wait": True}).encode("utf-8")
        req = urllib.request.Request(
            f"{APP_URL}/api/speak",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        res = json.loads(urllib.request.urlopen(req, timeout=180).read().decode("utf-8"))
        if res.get("ok") and res.get("audio_url"):
            wav = OUT_DIR / f"{name}.wav"
            _download_audio(res["audio_url"], wav)
            return wav, _wav_duration(wav)
    except Exception as e:
        print(f"  [voice skip {agent}]: {e}")
    return None


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    from playwright.sync_api import sync_playwright
    import imageio_ffmpeg

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    raw_dir = OUT_DIR / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    print("1/4 Ensuring all 5 killer Headcount voice clips are pre-cached...")
    hc_clips = _fetch_headcount_wavs()
    for who, txt, _p, dur in hc_clips:
        print(f"  READY {who}: {dur:.2f}s — {txt}")

    timeline: List[Tuple[float, str, str, Path]] = []  # (start_s, speaker, note, wav_path)
    notes: List[Tuple[float, str]] = []

    print("2/4 Recording live 1280x720 demo choreography with real typing...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel="chrome")
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(raw_dir),
            record_video_size={"width": 1280, "height": 720},
        )
        page = context.new_page()
        page.set_default_timeout(45000)
        t_start = time.time()

        def mark(label: str) -> float:
            elapsed = round(time.time() - t_start, 2)
            notes.append((elapsed, label))
            print(f"  [{elapsed:6.2f}s] {label}")
            return elapsed

        page.goto(APP_URL, wait_until="domcontentloaded")
        # Wait for live pills & 49 Meko tools dropdown to populate
        time.sleep(3.5)
        mark("Cold Open — Triad Studio v3.1 (all status pills green)")
        time.sleep(4.0)

        # Scene 2: Headcount (5 real cloned voices back-to-back!)
        # Uncheck browser audio during headless capture; we mux exact clean WAVs directly in ffmpeg!
        page.locator("#speakBack").uncheck()
        hc_t = mark("Click Headcount — 5 real cloned voices sound off")
        page.get_by_role("button", name="Headcount").click()
        cursor = hc_t + 0.4
        for who, txt, wav, dur in hc_clips:
            timeline.append((cursor, who, txt, wav))
            cursor += dur + 0.35
        # Hold on screen for the exact duration of all 5 voices!
        wait_hc = max(3.0, cursor - (time.time() - t_start) + 0.8)
        time.sleep(wait_hc)

        # Scene 3: Natural everyday chat (Evening on her own dedicated Groq key)
        chat_prompt = "Evening, tell these judges in one punchy line what makes this squad different."
        mark("Typing natural chat to Evening...")
        _human_type(page, "#swarmTask", chat_prompt, delay_ms=34)
        time.sleep(0.5)
        page.get_by_role("button", name="Run").click()
        _wait_card_count(page, 3, timeout_s=40)
        _wait_no_running(page, timeout_s=40)
        time.sleep(1.0)
        # Read Evening's real reply straight from the newest card
        ev_text = page.locator("#missionFeed .msg").last.locator("div").nth(1).inner_text().strip()
        mark(f"Evening replied: {ev_text[:90]}")
        ev_audio_t = time.time() - t_start
        ev_clip = _render_voice_clip("evening", ev_text, "clip_evening_chat")
        if ev_clip:
            timeline.append((ev_audio_t, "Evening", ev_text, ev_clip[0]))
            time.sleep(max(3.5, ev_clip[1] + 0.6))
        else:
            time.sleep(4.0)

        # Scene 4: Money Shot — Full 2-Lane Parallel Review Chain + Live Meko
        swarm_prompt = "Review https://mekodata.ai/ and verify prompt pass_through, secret scrubbing, and sandbox isolation."
        mark("Typing real engineering task with live URL...")
        _human_type(page, "#swarmTask", swarm_prompt, delay_ms=28)
        time.sleep(0.6)
        page.get_by_role("button", name="Run").click()
        _wait_card_count(page, 5, timeout_s=60)
        _wait_no_running(page, timeout_s=75)
        time.sleep(1.2)
        mark("2-Lane Parallel Review Chain completed (Ara Gatekeeper)")
        ara_summary = page.locator("#missionFeed .msg").last.locator(".muted").first.inner_text().strip()
        ara_audio_t = time.time() - t_start
        ara_clip = _render_voice_clip("ara", ara_summary, "clip_ara_gate")
        if ara_clip:
            timeline.append((ara_audio_t, "Ara", ara_summary, ara_clip[0]))
            time.sleep(max(4.5, ara_clip[1] + 0.8))
        else:
            time.sleep(5.0)

        # Scene 5: Live Meko 49-Tool Runner
        mark("Switch to Meko tab — run datapack_describe (live 49 tools)")
        page.locator('#rail button[data-view="meko"]').click()
        time.sleep(1.5)
        page.get_by_role("button", name="Run Tool").click()
        time.sleep(4.5)

        # Scene 6: Real Playwright Browser Automation + Inline Screenshot
        mark("Switch to Browser tab — live Playwright screenshot")
        page.locator('#rail button[data-view="browser"]').click()
        time.sleep(1.2)
        page.get_by_role("button", name="Run Automation").click()
        t_bw = time.time()
        while time.time() - t_bw < 30:
            if page.locator("#autoShotWrap img").count() > 0:
                break
            time.sleep(0.4)
        time.sleep(4.5)

        # Scene 7: Isolated Python Sandbox + 2-Qubit Quantum Simulator
        mark("Switch to Sandbox — Python isolation + 2-qubit Bell state")
        page.locator('#rail button[data-view="sandbox"]').click()
        time.sleep(1.0)
        page.get_by_role("button", name="Run Code").click()
        time.sleep(2.2)
        page.get_by_role("button", name="Simulate Circuit").click()
        time.sleep(4.0)

        mark("Return to Mission timeline — final hero hold")
        page.locator('#rail button[data-view="mission"]').click()
        time.sleep(3.5)

        video_path = Path(page.video.path())
        context.close()
        browser.close()

    print(f"3/4 Recorded raw video: {video_path} ({video_path.stat().st_size:,} bytes)")

    # Write clean voiceover cue sheet for Daniel's iPhone narration
    cue_lines = [
        "=== TRIAD STUDIO v3.1 — CONTEXTCON DEMO VIDEO TIMECODES ===",
        "Record your voiceover naturally on your iPhone (Voice Memos),",
        "pause silently where each AI voice clip plays, and we can drop your",
        "iPhone audio right onto Triad_ContextCon_Demo.mp4!",
        "",
        "--- SCENE CUES ---",
    ]
    for ts, label in notes:
        cue_lines.append(f"[{int(ts//60):02d}:{ts%60:05.2f}] {label}")
    cue_lines.extend(["", "--- AI VOICE CLIPS ALREADY MIXED IN ---"])
    for ts, who, txt, _w in timeline:
        cue_lines.append(f"[{int(ts//60):02d}:{ts%60:05.2f}] {who}: {txt}")
    cue_path = OUT_DIR / "VOICEOVER_TIMECODES.txt"
    cue_path.write_text("\n".join(cue_lines) + "\n", encoding="utf-8")

    # 4. Convert webm -> H.264 MP4 + mix every exact real Voicebox WAV at exact timestamps!
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    final_mp4 = OUT_DIR / "Triad_ContextCon_Demo.mp4"
    print(f"4/4 Muxing HD MP4 with {len(timeline)} real cloned voice clips...")

    cmd = [ffmpeg, "-y", "-i", str(video_path)]
    filter_parts: List[str] = []
    mix_inputs: List[str] = []
    for i, (ts, _who, _txt, wav) in enumerate(timeline, start=1):
        cmd.extend(["-i", str(wav)])
        delay_ms = max(0, int(round(ts * 1000)))
        filter_parts.append(f"[{i}:a]adelay={delay_ms}|{delay_ms},volume=1.0[a{i}]")
        mix_inputs.append(f"[a{i}]")

    if mix_inputs:
        filter_parts.append(f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=longest:normalize=0[aout]")
        cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "0:v", "-map", "[aout]"])
    cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", str(final_mp4)])
    subprocess.run(cmd, check=True)
    print(f"DONE! Final demo video: {final_mp4} ({final_mp4.stat().st_size:,} bytes)")
    print(f"Cue sheet: {cue_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
