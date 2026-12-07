# Tahap 1: build Tailwind menjadi frontend/shared/app.css (tanpa CDN di production)
FROM node:22-slim AS css
WORKDIR /build
COPY package.json tailwind.config.js ./
RUN npm install --no-audit --no-fund
COPY frontend ./frontend
COPY app/web/templates ./app/web/templates
RUN npm run css

# Tahap 2: aplikasi
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends mariadb-client \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn
COPY . .
COPY --from=css /build/frontend/shared/app.css frontend/shared/app.css
EXPOSE 8000
CMD ["gunicorn", "-b", "0.0.0.0:8000", "main:app"]
