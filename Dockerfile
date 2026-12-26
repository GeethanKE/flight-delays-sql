FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY flightdelay ./flightdelay
COPY sql ./sql
COPY data/sample ./data/sample
RUN useradd --create-home app && mkdir -p data/raw models reports && chown -R app data models reports
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "flightdelay.api:app", "--host", "0.0.0.0", "--port", "8000"]
