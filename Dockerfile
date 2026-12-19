FROM python:3.12-slim

# Install ffmpeg (includes ffprobe) and libfribidi0 (for Pillow raqm Hindi/RTL/ZWJ shaping).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libfribidi0 \
    && rm -rf /var/lib/apt/lists/*

# Install uv matching pyproject.toml / uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Install third-party dependencies first so Docker caches them across code edits.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Copy application source and Alembic migrations, then install the package.
COPY src ./src
COPY alembic.ini ./
COPY alembic ./alembic
RUN uv sync --frozen --no-dev --no-editable

# Run as a non-root user.
RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app
USER appuser

CMD ["memegen"]
