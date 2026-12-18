FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 SEMANTIC_MODE=off
WORKDIR /app

COPY requirements.txt requirements-semantic.txt ./
ARG SEMANTIC_ASSETS=0
RUN pip install --no-cache-dir -r requirements.txt && \
    if [ "$SEMANTIC_ASSETS" = "1" ]; then pip install --no-cache-dir -r requirements-semantic.txt; fi

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY scripts/provision_semantic_models.py ./scripts/provision_semantic_models.py
RUN if [ "$SEMANTIC_ASSETS" = "1" ]; then python scripts/provision_semantic_models.py; fi

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=45s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready', timeout=3)" || exit 1
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
