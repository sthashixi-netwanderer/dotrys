# Build the shadcn/ui renderer first, then embed it in the Python service.
FROM node:22-slim AS ui
WORKDIR /ui
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts
COPY components.json index.html vite.config.ts tsconfig.json tsconfig.app.json tsconfig.node.json ./
COPY src ./src
COPY public ./public
RUN npm run build

FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE uv.lock ./
COPY dotrys ./dotrys
COPY --from=ui /ui/dotrys/webui ./dotrys/webui
RUN pip install --no-cache-dir uv && uv sync --locked --no-dev

RUN useradd --create-home --uid 10001 dotrys \
    && mkdir -p /data /downloads \
    && chown -R dotrys:dotrys /data /downloads
USER dotrys

ENV DOTRYS_DATA_DIR=/data \
    DOTRYS_DOWNLOAD_DIR=/downloads \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"
EXPOSE 8765
VOLUME ["/data", "/downloads"]
CMD ["dotrys", "--host", "0.0.0.0", "--port", "8765"]
