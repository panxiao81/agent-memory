FROM ghcr.io/gitleaks/gitleaks:v8.30.1 AS gitleaks

FROM ghcr.io/astral-sh/uv:0.13.13-python3.12-trixie-slim AS builder
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1 \
    UV_PYTHON_DOWNLOADS=0
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable

# Must match the builder's Python: the venv's interpreter symlink points at /usr/local/bin/python3.
FROM python:3.12-slim-trixie
RUN groupadd --system --gid 999 nonroot \
    && useradd --system --gid 999 --uid 999 --no-create-home nonroot
COPY --from=gitleaks /usr/bin/gitleaks /usr/local/bin/gitleaks
COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    AGENT_MEMORY_HOST=0.0.0.0
USER 999:999
WORKDIR /app
EXPOSE 8000
ENTRYPOINT ["agent-memory"]
CMD ["serve"]
