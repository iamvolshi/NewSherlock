# syntax=docker/dockerfile:1.4
FROM python:3.11-slim

WORKDIR /app

COPY .build/wheels/ ./.build/wheels/
COPY pyproject.toml README.md ./
COPY src/ ./src/

RUN pip install --no-cache-dir --find-links ./.build/wheels -e .

# Serve the same production frontend used by Firebase Hosting.  The API's
# default static root is /app, so copy the public build into that root rather
# than leaving the stale development index/src frontend in charge.
COPY public/assets/ ./assets/
COPY public/index.html ./index.html

EXPOSE 8080
ENV PORT=8080

CMD ["python", "-m", "sherlock", "serve", "--host", "0.0.0.0", "--port", "8080"]
