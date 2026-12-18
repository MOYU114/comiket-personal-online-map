FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8080

WORKDIR /app

# Install Cloud Run dependencies (Google auth + PyMuPDF with built-in CJK font for vector PDF export)
COPY requirements-cloud.txt ./
RUN pip install --no-cache-dir -r requirements-cloud.txt

# Copy application code, static assets, AI skill template, and initial data
COPY app.py ./
COPY backend ./backend
COPY static ./static
COPY docs/skills ./docs/skills
COPY data ./data

# Non-root runtime user with write access to /app/data
RUN useradd --create-home --uid 10001 appuser && \
    chown -R appuser:appuser /app/data
USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/healthz', timeout=3)" || exit 1

CMD ["python3", "app.py"]
