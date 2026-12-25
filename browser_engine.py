"""browser_engine.py — Real multi-engine browser automation (Playwright + Selenium + Safe Fetch).

Zero fake outputs: checks real installed packages and uses the machine's installed
Chrome/Edge browser when available. All screenshots are saved under artifacts/screenshots/
and served back to the Antigravity-style desktop workbench.
"""
from __future__ import annotations

import importlib.metadata
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent
SHOTS_DIR = ROOT / "artifacts" / "screenshots"
_BLOCKED_HOSTS = {"169.254.169.254", "metadata.google.internal", "localhost", "127.0.0.1", "0.0.0.0", "::1"}
_SAFE_SHOT_RE = re.compile(r"^[a-zA-Z0-9._-]+\.png$")


def _validate_url(raw_url: str, *, allow_localhost: bool = False) -> str:
    url = str(raw_url or "").strip()
    if not url:
        raise ValueError("URL is required.")
    if "://" in url and not re.match(r"^https?://", url, re.IGNORECASE):
        raise ValueError("Only http:// or https:// URLs are allowed.")
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("Only http:// or https:// URLs are allowed.")
    host = (parsed.hostname or "").lower()
    if not allow_localhost and (host in _BLOCKED_HOSTS or host.startswith("169.254.")):
        raise ValueError(f"Blocked host: {host}")
    return url


def _pkg_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except Exception:
        return None


def _find_chrome_channel() -> str | None:
    for p in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ):
        if Path(p).exists():
            return "chrome"
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if Path(p).exists():
            return "msedge"
    return None


def engine_status() -> Dict[str, Any]:
    pw_ver = _pkg_version("playwright")
    se_ver = _pkg_version("selenium")
    ch = _find_chrome_channel()
    return {
        "playwright": {"installed": bool(pw_ver), "version": pw_ver, "channel": ch or "chromium"},
        "selenium": {"installed": bool(se_ver), "version": se_ver, "browser": ch or "chrome"},
        "chrome_channel": ch,
    }


def resolve_screenshot_path(filename: str) -> Path:
    name = Path(str(filename or "")).name
    if not _SAFE_SHOT_RE.match(name):
        raise ValueError("Invalid screenshot filename.")
    p = (SHOTS_DIR / name).resolve()
    if p.parent != SHOTS_DIR.resolve() or not p.exists():
        raise FileNotFoundError(f"Screenshot not found: {name}")
    return p


def _new_shot_name(engine: str) -> Path:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    return SHOTS_DIR / f"{engine}_{int(time.time() * 1000)}.png"


def run_playwright(
    action: str,
    url: str,
    *,
    selector: str = "",
    text: str = "",
    script: str = "",
    headless: bool = True,
    timeout_ms: int = 20000,
) -> Dict[str, Any]:
    safe_url = _validate_url(url)
    act = (action or "screenshot").strip().lower()
    t0 = time.time()
    from playwright.sync_api import sync_playwright

    channel = _find_chrome_channel()
    launch_kwargs: Dict[str, Any] = {"headless": bool(headless)}
    if channel:
        launch_kwargs["channel"] = channel

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_default_timeout(timeout_ms)
            resp = page.goto(safe_url, wait_until="domcontentloaded")
            status = resp.status if resp else None
            eval_result: Any = None
            action_note = f"Navigated to {page.url}"

            if act == "click":
                if not selector.strip():
                    raise ValueError("Selector is required for click action.")
                page.locator(selector.strip()).first.click()
                page.wait_for_load_state("domcontentloaded")
                action_note = f"Clicked {selector.strip()}"
            elif act == "type":
                if not selector.strip():
                    raise ValueError("Selector is required for type action.")
                page.locator(selector.strip()).first.fill(str(text or ""))
                action_note = f"Filled {selector.strip()}"
            elif act == "eval":
                if not script.strip():
                    raise ValueError("JS script is required for eval action.")
                eval_result = page.evaluate(script)
                action_note = "Evaluated JS"

            title = page.title() or ""
            body_text = (page.locator("body").inner_text() or "").strip()
            body_text = re.sub(r"\s+", " ", body_text)[:2500]
            links: List[Dict[str, str]] = page.evaluate(
                """() => Array.from(document.querySelectorAll('a[href]')).slice(0, 25).map(a => ({
                    text: (a.innerText || '').trim().slice(0, 80),
                    href: a.href
                }))"""
            )
            shot_path = _new_shot_name("playwright")
            page.screenshot(path=str(shot_path), full_page=False)
            return {
                "ok": True,
                "engine": "playwright",
                "channel": channel or "chromium",
                "action": act,
                "note": action_note,
                "url": page.url,
                "http_status": status,
                "title": title,
                "text_preview": body_text,
                "links": links,
                "eval_result": eval_result,
                "screenshot": shot_path.name,
                "screenshot_url": f"/api/browser/screenshot/{shot_path.name}",
                "ms": int((time.time() - t0) * 1000),
            }
        finally:
            browser.close()


def run_selenium(
    action: str,
    url: str,
    *,
    selector: str = "",
    text: str = "",
    script: str = "",
    headless: bool = True,
    timeout_s: float = 20.0,
) -> Dict[str, Any]:
    safe_url = _validate_url(url)
    act = (action or "screenshot").strip().lower()
    t0 = time.time()
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options as ChromeOptions
    from selenium.webdriver.common.by import By

    opts = ChromeOptions()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--window-size=1280,800")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-sandbox")

    driver = webdriver.Chrome(options=opts)
    try:
        driver.set_page_load_timeout(timeout_s)
        driver.get(safe_url)
        eval_result: Any = None
        action_note = f"Navigated to {driver.current_url}"

        if act == "click":
            if not selector.strip():
                raise ValueError("CSS selector is required for click action.")
            driver.find_element(By.CSS_SELECTOR, selector.strip()).click()
            action_note = f"Clicked {selector.strip()}"
        elif act == "type":
            if not selector.strip():
                raise ValueError("CSS selector is required for type action.")
            el = driver.find_element(By.CSS_SELECTOR, selector.strip())
            el.clear()
            el.send_keys(str(text or ""))
            action_note = f"Typed into {selector.strip()}"
        elif act == "eval":
            if not script.strip():
                raise ValueError("JS script is required for eval action.")
            eval_result = driver.execute_script(script)
            action_note = "Executed JS"

        title = driver.title or ""
        body_text = re.sub(r"\s+", " ", (driver.execute_script("return document.body ? document.body.innerText : ''") or "")).strip()[:2500]
        links = driver.execute_script(
            """return Array.from(document.querySelectorAll('a[href]')).slice(0, 25).map(a => ({
                text: (a.innerText || '').trim().slice(0, 80),
                href: a.href
            }))"""
        ) or []
        shot_path = _new_shot_name("selenium")
        driver.save_screenshot(str(shot_path))
        return {
            "ok": True,
            "engine": "selenium",
            "action": act,
            "note": action_note,
            "url": driver.current_url,
            "title": title,
            "text_preview": body_text,
            "links": links,
            "eval_result": eval_result,
            "screenshot": shot_path.name,
            "screenshot_url": f"/api/browser/screenshot/{shot_path.name}",
            "ms": int((time.time() - t0) * 1000),
        }
    finally:
        driver.quit()


def run_browser_action(
    engine: str,
    action: str,
    url: str,
    *,
    selector: str = "",
    text: str = "",
    script: str = "",
    headless: bool = True,
) -> Dict[str, Any]:
    eng = (engine or "playwright").strip().lower()
    if eng == "playwright":
        return run_playwright(action, url, selector=selector, text=text, script=script, headless=headless)
    if eng == "selenium":
        return run_selenium(action, url, selector=selector, text=text, script=script, headless=headless)
    raise ValueError(f"Unsupported browser engine: {eng!r}. Use 'playwright' or 'selenium'.")
