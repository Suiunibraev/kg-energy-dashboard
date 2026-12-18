# Build from the repository root:  docker build -f backend/Dockerfile -t kg-energy-api .
# The analytical core (energy_dashboard/) and packaged data (data/) are shared with the legacy app.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY energy_dashboard/ energy_dashboard/
COPY data/ data/
COPY backend/app/ backend/app/

WORKDIR /app/backend
ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers"]
