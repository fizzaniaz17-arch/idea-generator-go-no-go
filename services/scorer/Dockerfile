FROM python:3.12-slim AS build
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt
ARG INSTALL_MODEL_RUNTIME=false
COPY services/scorer/requirements-model.txt /tmp/requirements-model.txt
RUN if [ "$INSTALL_MODEL_RUNTIME" = "true" ]; then \
    pip install --no-cache-dir --prefix=/install -r /tmp/requirements-model.txt; \
    fi
FROM python:3.12-slim
RUN useradd --uid 10001 --create-home app
WORKDIR /app
COPY --from=build /install /usr/local
COPY --chown=10001:10001 services ./services
COPY --chown=10001:10001 rubrics ./rubrics
COPY --chown=10001:10001 jobs/finetune/modeling.py ./jobs/finetune/modeling.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["uvicorn", "services.scorer.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
