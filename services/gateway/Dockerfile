FROM python:3.12-slim AS build
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
RUN useradd -m app && mkdir -p /app/data && chown app:app /app/data
WORKDIR /app
COPY --from=build /install /usr/local
COPY services ./services
ENV APP_ENV=development DATABASE_URL=sqlite:///./data/idea_validator.db
USER app
EXPOSE 8000
CMD ["uvicorn", "services.gateway.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
