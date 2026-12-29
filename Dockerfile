FROM node:24.24.0-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS web
WORKDIR /src/frontend
COPY frontend/package*.json ./
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi \
    && npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11.18-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
COPY backend/requirements.lock /tmp/requirements.lock
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi \
    && python -m pip install --disable-pip-version-check --no-cache-dir --timeout 100 -r /tmp/requirements.lock \
    && python -m pip check \
    && install -d -m 700 -o 10001 -g 10001 /app/runtime
COPY --from=web --chown=10001:10001 /src/frontend/dist /app/frontend/dist
COPY --chown=10001:10001 backend/ /app/backend/
COPY --chown=10001:10001 knowledge/ /app/knowledge/
COPY --chown=10001:10001 docs/ /app/docs/
COPY --chown=10001:10001 evaluation/results/reports/ /app/evaluation/results/reports/
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=4 \
    CMD ["python", "-c", "import json, urllib.request as h; r=json.load(h.urlopen('http://127.0.0.1:8000/api/v1/health',timeout=2)); exit(0 if r['database']=='ok' and r['index']=='ready' else 1)"]
CMD ["python", "-m", "backend.container"]
