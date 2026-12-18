FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DIRELY_DB_PATH=/app/data/direly.sqlite3 DIRELY_PUBLIC_DEMO=true
WORKDIR /app
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && useradd --create-home --uid 10001 direly && mkdir -p /app/data && chown direly:direly /app/data
COPY backend/ backend/
COPY --from=frontend /app/frontend/dist frontend/dist
USER direly
EXPOSE 8000
CMD ["sh","-c","exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
