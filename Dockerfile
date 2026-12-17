# slim: no compilers and -dev packages, so far fewer findings in the image scan (backend#59). Every
# dependency comes as a wheel. upgrade: Debian fixes reach the image before the next base image.
FROM python:3.13-slim-trixie

# Set working directory
WORKDIR /app

RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

# Copy dependency files first for better caching
COPY pyproject.toml ./

# Copy application code (needed for editable install)
COPY app/ ./app/
COPY configs/ ./configs/
COPY schema/ ./schema/

# Install the project in editable mode with dependencies, and the config schemas from schema/. pip goes
# afterwards: nothing runs it, and its vendored packages (msgpack, urllib3) are old.
RUN pip install --no-cache-dir ./schema -e ".[server]" && pip uninstall -y pip

# Create groups directory for server mode config storage
RUN mkdir -p /app/groups

# Enable server mode via environment variable
ENV TSCONFIG_SERVER_MODE=true
ENV TSCONFIG_CONFIG_ROOT=/app/groups
ENV TSCONFIG_BASE_URL="/tsconfig"
ENV TSCONFIG_PORT=8000

# Health check to verify the application is running (Python instead of curl, which slim lacks)
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python3 -c "import os, urllib.request; urllib.request.urlopen('http://localhost:' + os.environ['TSCONFIG_PORT'] + os.environ['TSCONFIG_BASE_URL'] + '/docs', timeout=5)" || exit 1

# Run the application
CMD ["/bin/sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${TSCONFIG_PORT}"]

