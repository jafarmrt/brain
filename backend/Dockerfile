FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/backend

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .
RUN BRAIN_DEBUG=1 python manage.py collectstatic --noinput

RUN useradd --create-home brain && mkdir -p /app/data/private && chown -R brain /app/data
USER brain

EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn brain.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 600"]
