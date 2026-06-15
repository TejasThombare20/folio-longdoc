# One image, all services — the command (uvicorn target) differs per service.
FROM python:3.12-slim

# System deps: Tesseract (OCR fallback), Poppler (PDF rendering), libgl (Marker/torch).
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        poppler-utils \
        libgl1 \
        libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps first for better layer caching.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir "google-cloud-storage>=2.14" "google-cloud-tasks>=2.16"

COPY . .

ENV PYTHONUNBUFFERED=1 \
    PORT=8000

# Default to the api-gateway; override `command` per service in compose / Cloud Run.
CMD ["sh", "-c", "uvicorn workers.api:app --host 0.0.0.0 --port ${PORT}"]
