FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice-writer \
    default-jre-headless \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

RUN groupadd -g 1000 appuser && \
    useradd -u 1000 -g 1000 -m -s /bin/bash appuser && \
    mkdir -p /var/log/ec/docs && \
    chown -R appuser:appuser /app /var/log/ec

COPY --chown=appuser:appuser . /app

USER appuser

EXPOSE 8766

ENV PYTHONUNBUFFERED=1
ENV EC_DOCS_PORT=8766
ENV EC_DOCS_LOG_PATH=/var/log/ec/docs/docs.jsonl

CMD ["gunicorn", "--workers", "2", "--threads", "4", "--timeout", "120", "--bind", "0.0.0.0:8766", "ec_docs.api:app"]
