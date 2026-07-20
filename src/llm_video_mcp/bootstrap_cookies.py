"""`llm-video-mcp bootstrap-cookies`: harvest fresh cookies for cookie-gated platforms.

Launches a SEPARATE Chrome instance (dedicated --user-data-dir), keeps a
douyin.com page open for ~90 s so the site issues fresh (non-login) cookies,
then closes only that instance and exports a Netscape-format cookies.txt that
yt-dlp can reuse via `--cookies`. The user's own browser is never touched.

Verified path (2026-07-20, see project feasibility report §8): fresh cookies
like ttwid / s_v_web_id / __ac_signature are sufficient for douyin metadata
extraction; ~7 cookies after 30 s is NOT enough, ~40 after 60-90 s works.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .cache import default_cache_root

SEED_URL = "https://www.douyin.com/video/6950251282489675042"
DEFAULT_WAIT_SEC = 90

_CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    str(Path.home() / r"AppData\Local\Google\Chrome\Application\chrome.exe"),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
]


_UA_TEMPLATES = {
    "win32": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"),
    "darwin": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"),
    "linux": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"),
}
_UA_FALLBACK_MAJOR = "131"


def chrome_user_agent(chrome_path: str | None = None) -> str:
    """User-Agent matching the local Chrome.

    Douyin's `__ac_signature` cookie is bound to the browser UA, so yt-dlp
    must replay the cookies with the same UA or the detail API rejects the
    request ("Fresh cookies ... needed") even though the cookies are valid.
    """
    major = None
    if sys.platform == "win32":
        path = chrome_path or find_chrome()
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 f"(Get-Item '{path}').VersionInfo.ProductVersion"],
                capture_output=True, text=True, check=False, timeout=15)
            ver = out.stdout.strip().split(".")[0]
            if ver.isdigit():
                major = ver
        except Exception:
            pass
    tpl = _UA_TEMPLATES.get(sys.platform, _UA_TEMPLATES["linux"])
    return tpl.format(major=major or _UA_FALLBACK_MAJOR)


def find_chrome() -> str:
    found = shutil.which("chrome") or shutil.which("google-chrome") or shutil.which("chromium")
    if found:
        return found
    for cand in _CHROME_CANDIDATES:
        if Path(cand).exists():
            return cand
    raise RuntimeError(
        "Chrome/Chromium not found. Install Chrome, or export cookies.txt manually "
        "with a browser extension and pass cookies=<path> to the tools."
    )


def _kill_instance(profile_dir: str) -> None:
    """Kill only the Chrome instance launched with this profile dir."""
    if sys.platform == "win32":
        needle = profile_dir.replace("\\", "\\\\")
        ps = (
            "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
            f"Where-Object {{$_.CommandLine -like '*{needle}*'}} | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, check=False)
    else:
        subprocess.run(["pkill", "-f", profile_dir], capture_output=True, check=False)


def _close_instance(proc: subprocess.Popen, profile_dir: str) -> None:
    """Close only the Chrome instance launched with this profile dir.

    A graceful close (WM_CLOSE via `taskkill` without /F) lets Chrome flush
    the cookie DB to disk; a hard kill loses cookies that were set since the
    last periodic commit, which made the yt-dlp export flaky.
    """
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T"],
                       capture_output=True, check=False)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass
    _kill_instance(profile_dir)  # force-kill any stragglers of THIS instance
    time.sleep(3)  # let Chrome finish flushing the cookie DB to disk


def bootstrap_cookies(wait_sec: int = DEFAULT_WAIT_SEC, out: str | None = None,
                      url: str = SEED_URL) -> Path:
    chrome = find_chrome()
    out_path = Path(out) if out else default_cache_root() / "cookies.txt"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    profile_dir = tempfile.mkdtemp(prefix="llm-video-mcp-chrome-")
    print(f"[bootstrap] launching separate Chrome instance (profile: {profile_dir})")
    print(f"[bootstrap] opening {url} — keeping it open for {wait_sec}s to collect fresh cookies…")
    proc = subprocess.Popen(
        [chrome, f"--user-data-dir={profile_dir}", "--no-first-run",
         "--no-default-browser-check", "--disable-session-crashed-bubble", url],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(wait_sec)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        _kill_instance(profile_dir)
        time.sleep(2)  # let Chrome flush the cookie DB to disk

    print("[bootstrap] exporting cookies.txt via yt-dlp…")
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--cookies-from-browser", f"chrome:{profile_dir}",
        "--cookies", str(out_path),
        "--user-agent", chrome_user_agent(chrome),
        "--skip-download", "--no-warnings",
        url,
    ]
    # Douyin's risk control intermittently rejects the detail API even with
    # fresh cookies, so retry the export a few times before giving up.
    export = None
    for attempt in range(1, 4):
        export = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if export.returncode == 0 and out_path.exists():
            break
        print(f"[bootstrap] export attempt {attempt}/3 failed, retrying…")
        time.sleep(10)
    shutil.rmtree(profile_dir, ignore_errors=True)
    if export.returncode != 0 or not out_path.exists():
        raise RuntimeError(f"cookie export failed: {export.stderr[-1000:]}")
    print(f"[bootstrap] done → {out_path}")
    print("[bootstrap] pass this file to the tools as cookies=… or to yt-dlp via --cookies")
    return out_path


def cli(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="llm-video-mcp bootstrap-cookies")
    parser.add_argument("--wait", type=int, default=DEFAULT_WAIT_SEC,
                        help="seconds to keep the page open (default: 90)")
    parser.add_argument("--out", default=None, help="output cookies.txt path")
    parser.add_argument("--url", default=SEED_URL, help="page used to collect cookies")
    args = parser.parse_args(argv)
    bootstrap_cookies(wait_sec=args.wait, out=args.out, url=args.url)
