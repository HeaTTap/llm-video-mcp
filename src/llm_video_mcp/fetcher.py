"""Input acquisition: local file paths and URLs (yt-dlp)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .cache import default_cache_root

_FORMAT = "bv*[height<=720]+ba/b[height<=720]/b"


def is_url(source: str) -> bool:
    return source.startswith("http://") or source.startswith("https://")


def fetch(source: str, cookies: str | None = None, work_dir: Path | None = None) -> Path:
    """Resolve `source` to a local video file path.

    Local paths are returned as-is (after existence check); URLs go through
    yt-dlp. `cookies` may point to a Netscape-format cookies.txt (e.g. produced
    by `llm-video-mcp bootstrap-cookies`). Proxy is honored via the standard
    http_proxy/https_proxy environment variables.
    """
    if not is_url(source):
        p = Path(source).expanduser()
        if not p.exists():
            raise FileNotFoundError(f"local video not found: {p}")
        return p.resolve()

    work_dir = work_dir or (default_cache_root() / "downloads")
    work_dir.mkdir(parents=True, exist_ok=True)
    out_tpl = str(work_dir / "%(extractor)s-%(id)s.%(ext)s")
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
        "-f", _FORMAT,
        "--merge-output-format", "mp4",
        "-o", out_tpl,
        "--print", "after_move:filepath",
        source,
    ]
    if cookies:
        from .bootstrap_cookies import chrome_user_agent
        cmd[2:2] = ["--cookies", cookies, "--user-agent", chrome_user_agent()]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        hint = ""
        if "cookies" in proc.stderr.lower():
            hint = (" Hint: this platform likely needs fresh cookies — run "
                    "`llm-video-mcp bootstrap-cookies` once and pass "
                    "cookies=~/.cache/llm-video-mcp/cookies.txt.")
        raise RuntimeError(f"yt-dlp failed for {source}: {proc.stderr[-1500:]}{hint}")
    path = Path(proc.stdout.strip().splitlines()[-1])
    if not path.exists():
        raise RuntimeError(f"yt-dlp reported success but file missing: {path}")
    return path
