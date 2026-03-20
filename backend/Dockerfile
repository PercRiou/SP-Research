FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends clingo \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN python -m pip install --no-cache-dir -r backend/requirements.txt

# Backend code
COPY backend/ ./backend/

# Curriculum CSVs (used by seed_from_csv)
COPY cpe_ece_department/ ./cpe_ece_department/

WORKDIR /app/backend

# Make entrypoint script executable
RUN sed -i 's/\r$//' docker-entrypoint.sh
RUN chmod +x docker-entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["/bin/bash", "docker-entrypoint.sh"]
