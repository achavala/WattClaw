FROM python:3.12-slim

WORKDIR /app

# Build deps for tiktoken / sqlite3 are already in -slim; add git for worktrees.
RUN apt-get update && apt-get install -y --no-install-recommends git ripgrep \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml /app/pyproject.toml
COPY wattclaw /app/wattclaw

RUN pip install --no-cache-dir -e ".[dashboard]"

ENV WATTCLAW_HOME=/data
VOLUME ["/data", "/repos"]

EXPOSE 8501

CMD ["wattclaw", "dashboard", "--repo", "/repos", "--port", "8501"]
