FROM python:3.12-slim

WORKDIR /app/backend
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        nodejs \
        npm \
        libgl1 \
        libglib2.0-0 \
        libsm6 \
        libxext6 \
        libxrender1 \
    && rm -rf /var/lib/apt/lists/*
RUN npm install -g @openai/codex
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
WORKDIR /app/backend
