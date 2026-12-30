FROM python:3.11-slim

WORKDIR /app

RUN groupadd -g 1000 appuser && useradd -u 1000 -g 1000 -m -s /bin/bash appuser

RUN mkdir -p /var/log/ec/core && chown -R appuser:appuser /var/log/ec

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY ec_core ./ec_core
COPY scripts ./scripts
COPY VERSION ./VERSION

RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8765

ENV EC_SERVICE_NAME=core
ENV EC_CORE_API_HOST=0.0.0.0
ENV EC_CORE_API_PORT=8765
ENV PYTHONUNBUFFERED=1

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/v1/health', timeout=3)" || exit 1

CMD ["python", "-m", "ec_core.api"]
