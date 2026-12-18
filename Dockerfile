FROM python:3.11-slim

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# OCR для сканированных PDF: движок Tesseract и языковые пакеты.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-rus \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m appuser

COPY . .

RUN chown -R appuser:appuser /app

USER appuser

ENV PHISHNET_HOST=0.0.0.0

CMD ["python", "-m", "backend.main"]
