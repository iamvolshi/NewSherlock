FROM python:3.11-slim
WORKDIR /app
# Vendor ERIE (frozen 5497446) — local path dependency, not on PyPI
COPY vendor/erie ./vendor/erie
RUN pip install --no-cache-dir ./vendor/erie
COPY pyproject.toml README.md ./
COPY src/ ./src/
# Install Sherlock without re-resolving erie version (vendor is 1.0.2, pyproject pins 0.1.0 for local dev)
RUN pip install --no-cache-dir --no-deps -e . \
 && pip install --no-cache-dir fastapi uvicorn python-multipart requests firebase-admin
# Frontend is served via FastAPI StaticFiles from project root; copy public for Hosting build
COPY public/ ./public/
COPY index.html ./index.html
EXPOSE 8080
ENV PORT=8080
# Cloud Run expects 0.0.0.0, not 127.0.0.1 (cli.py:449 defaults 127.0.0.1)
CMD ["python", "-m", "sherlock", "serve", "--host", "0.0.0.0", "--port", "8080"]
