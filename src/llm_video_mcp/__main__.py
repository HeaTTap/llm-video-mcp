"""CLI entry: `llm-video-mcp` runs the MCP server; subcommands for utilities."""

from __future__ import annotations

import sys


def main() -> None:
    argv = sys.argv[1:]
    if argv and argv[0] == "bootstrap-cookies":
        from .bootstrap_cookies import cli
        cli(argv[1:])
        return
    from .server import run
    run()


if __name__ == "__main__":
    main()
