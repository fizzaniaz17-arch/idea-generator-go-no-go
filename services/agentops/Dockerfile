FROM python:3.12-slim AS build
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir --prefix=/install --only-binary=:all: --require-hashes -r requirements.lock

FROM python:3.12-slim
RUN useradd --uid 10001 --create-home app \
    && mkdir -p /app/data /data \
    && chown -R 10001:10001 /app /data
WORKDIR /app
COPY --from=build /install /usr/local
COPY --chown=10001:10001 services ./services
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["uvicorn", "services.agentops.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
