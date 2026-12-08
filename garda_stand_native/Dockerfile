FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/weeest18/Demostration_mask" \
      org.opencontainers.image.title="garda-theme-viewer" \
      org.opencontainers.image.description="Read-only multi-theme viewer for generated source and masked databases"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY garda_stand_native/requirements.txt /tmp/viewer-requirements.txt
RUN pip install -r /tmp/viewer-requirements.txt

COPY garda_stand ./garda_stand
COPY garda_stand_native/demo ./garda_stand_native/demo
RUN groupadd --system --gid 10001 viewer \
    && useradd --system --uid 10001 --gid viewer --home-dir /app viewer \
    && chown -R viewer:viewer /app

USER viewer
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"
CMD ["python", "/app/garda_stand_native/demo/server.py", "--config", "/app/garda_stand_native/demo/connections.json", "--host", "0.0.0.0", "--port", "8080"]
