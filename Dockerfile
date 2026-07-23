FROM python:3.13-slim

# ffmpeg is required by frames.py to extract scene thumbnails from reels.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Railway injects $PORT at runtime; shell form so the variable expands.
# Serve the FastAPI app (app.py), NOT the CLI entrypoint (main.py).
CMD uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}
