# DocuMind AI - FastAPI backend (Railway)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TIKTOKEN_CACHE_DIR=/opt/tiktoken

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt \
 # Bake the tokenizer file into the image so containers never download it at runtime
 && python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

COPY app ./app

RUN useradd --create-home --uid 1000 appuser
USER appuser

EXPOSE 8000
# Railway injects $PORT. One worker: background indexing + rate limiter are in-process.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
