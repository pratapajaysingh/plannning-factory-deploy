FROM python:3.14-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY config config
COPY apps/api apps/api
WORKDIR /app/apps/api
RUN uv sync --frozen --no-dev --extra live --extra postgres
RUN useradd --create-home factory && mkdir -p /app/data && chown factory /app/data
USER factory
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "factory.api:app", "--no-access-log", "--host", "0.0.0.0", "--port", "8000"]
