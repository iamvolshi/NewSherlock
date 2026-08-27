# syntax=docker/dockerfile:1.4
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update \
 && apt-get install -y --no-install-recommends git openssh-client \
 && rm -rf /var/lib/apt/lists/*

# Populate GitHub host key inside the image so the ERIE git+ssh clone during
# the pip install step (which receives only the deploy key via BuildKit SSH
# mount) can verify the host without an interactive prompt.
RUN mkdir -p /root/.ssh && ssh-keyscan github.com >> /root/.ssh/known_hosts

COPY pyproject.toml README.md ./
COPY src/ ./src/

RUN --mount=type=ssh pip install --no-cache-dir -e .

COPY public/ ./public/
COPY index.html ./index.html

EXPOSE 8080
ENV PORT=8080

# Cloud Run expects 0.0.0.0, not 127.0.0.1 (cli.py:449 defaults 127.0.0.1)
CMD ["python", "-m", "sherlock", "serve", "--host", "0.0.0.0", "--port", "8080"]
