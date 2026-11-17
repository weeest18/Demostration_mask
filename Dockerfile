# Стенд маскирования ПДн: генерация БД + сравнение исходной и замаскированной БД
FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/weeest18/Demostration_mask" \
      org.opencontainers.image.title="garda-stand" \
      org.opencontainers.image.description="Генерация БД с ПДн и сравнение исходной и замаскированной БД"

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt .
# все драйверы ставятся из готовых wheel-пакетов, компилятор не нужен
RUN pip install -r requirements.txt

COPY run.py ./
COPY garda_stand ./garda_stand
RUN useradd --system --uid 10001 --home /app stand && chown -R stand /app
USER stand

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"
# --config: необязательный файл с готовыми подключениями (смонтируйте его в /app/connections.json)
CMD ["python", "run.py", "--host", "0.0.0.0", "--port", "8080", "--config", "/app/connections.json"]
