# --- 1. Build the front end ---
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ .
RUN npm run build

# --- 2. The Django app ---
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/backend

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .
COPY --from=frontend /app/backend/web/static/web ./web/static/web
RUN BRAIN_DEBUG=1 python manage.py collectstatic --noinput

RUN useradd --create-home brain && mkdir -p /app/data/private && chown -R brain /app/data
USER brain

EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn brain.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 600"]
