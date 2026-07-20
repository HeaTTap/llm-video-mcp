"""Tests for the cookie-bootstrap UA helper and fetcher cookie handling."""

from __future__ import annotations

import subprocess
import sys

import pytest

from llm_video_mcp import bootstrap_cookies, fetcher


def test_chrome_user_agent_uses_local_chrome_version(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(bootstrap_cookies, "find_chrome", lambda: r"C:\chrome.exe")

    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="150.0.7871.127\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    ua = bootstrap_cookies.chrome_user_agent()
    assert "Chrome/150.0.0.0" in ua
    assert "Windows NT 10.0" in ua


def test_chrome_user_agent_falls_back_when_version_unknown(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(bootstrap_cookies, "find_chrome", lambda: r"C:\chrome.exe")

    def fake_run(cmd, **kwargs):
        raise OSError("powershell missing")

    monkeypatch.setattr(subprocess, "run", fake_run)
    ua = bootstrap_cookies.chrome_user_agent()
    assert ua.startswith("Mozilla/5.0")
    assert "Chrome/" in ua


def test_fetch_passes_matching_ua_with_cookies(monkeypatch, tmp_path):
    video = tmp_path / "out.mp4"
    video.write_bytes(b"x")
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout=f"{video}\n", stderr="")

    monkeypatch.setattr(fetcher.subprocess, "run", fake_run)
    monkeypatch.setattr(bootstrap_cookies, "chrome_user_agent", lambda: "UA-TEST")
    fetcher.fetch("https://www.douyin.com/video/123", cookies="cookies.txt",
                  work_dir=tmp_path)
    cmd = captured["cmd"]
    assert "--cookies" in cmd and "cookies.txt" in cmd
    assert cmd[cmd.index("--user-agent") + 1] == "UA-TEST"


def test_fetch_without_cookies_sends_no_ua(monkeypatch, tmp_path):
    video = tmp_path / "out.mp4"
    video.write_bytes(b"x")
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout=f"{video}\n", stderr="")

    monkeypatch.setattr(fetcher.subprocess, "run", fake_run)
    fetcher.fetch("https://v.qq.com/x/page/abc.html", work_dir=tmp_path)
    assert "--user-agent" not in captured["cmd"]


@pytest.mark.parametrize("platform,needle", [
    ("darwin", "Macintosh"),
    ("linux", "X11; Linux"),
])
def test_chrome_user_agent_templates(monkeypatch, platform, needle):
    monkeypatch.setattr(sys, "platform", platform)
    assert needle in bootstrap_cookies.chrome_user_agent()
