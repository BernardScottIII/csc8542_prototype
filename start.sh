#!/bin/bash

echo "Activating virtual environment..."
source .venv/bin/activate

echo "Starting containers..."
docker compose up -d

echo "Starting FastAPI..."
uvicorn app.main:app --reload