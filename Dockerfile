FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV APP_ENV=production FLASK_APP=run.py PYTHONUNBUFFERED=1
EXPOSE 8000
# Apply migrations, then serve with gunicorn (1 worker keeps one copy of the CNN in memory).
CMD ["sh", "-c", "flask db upgrade && gunicorn -w 1 --threads 4 -t 120 -b 0.0.0.0:8000 'app:create_app()'"]
