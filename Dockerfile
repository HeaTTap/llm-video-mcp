# llm-video-mcp: MCP stdio server for video analysis (frames + transcript).
# The server answers MCP initialize/tools-list immediately: faster-whisper
# models are loaded lazily on first transcription call, and cookies/network
# are only needed when analyzing remote URLs.

FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

CMD ["llm-video-mcp"]
