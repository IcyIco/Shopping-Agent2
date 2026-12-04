FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
WORKDIR /opt/shop/backend
COPY backend/requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir -r requirements.txt && pip check
COPY backend/app app
COPY backend/migrations migrations
COPY backend/scripts scripts
COPY backend/alembic.ini .
COPY data /opt/shop/data
RUN useradd -r -u 10001 -m shop && mkdir -p /models && chown shop /models
USER shop
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers","--root-path","/api"]
