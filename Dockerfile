# MediFact AI — production image (Render, or any Docker host)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TESSERACT_CMD=tesseract \
    MEDIFACT_DB_PATH=/var/data/medifact.db \
    MEDIFACT_UPLOAD_DIR=/var/data/uploads \
    PORT=8501

# Tesseract OCR with English + Urdu, and the runtime libraries OpenCV needs
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-urd libglib2.0-0 libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --create-home --uid 10001 medifact \
    && mkdir -p /var/data && chown -R medifact:medifact /var/data /app
USER medifact

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD curl -fs "http://localhost:${PORT}/_stcore/health" || exit 1

# Render injects $PORT; bind to all interfaces
CMD ["sh", "-c", "streamlit run app.py --server.port=${PORT} --server.address=0.0.0.0 --server.headless=true --browser.gatherUsageStats=false"]
