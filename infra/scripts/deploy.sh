#!/bin/bash
# LOF Internal Platform — Full Deploy Script
# Run this on the server to pull latest and rebuild all services.
# Usage: bash scripts/deploy.sh

set -e

echo "=== LOF Internal — Deploying ==="

# Pull latest code
echo "[1/4] Pulling latest from git..."
git pull

# Check .env exists
if [ ! -f .env ]; then
  echo "ERROR: .env file not found. Copy .env.example to .env and fill in values."
  exit 1
fi

# Rebuild and restart all services (run from project root)
echo "[2/4] Building Docker images..."
docker compose -f infra/docker-compose.yml build --no-cache

echo "[3/4] Restarting services..."
docker compose -f infra/docker-compose.yml up -d

echo "[4/4] Checking health..."
sleep 5
curl -sf http://localhost/health && echo " Backend OK" || echo " Backend not responding"

echo "=== Deploy complete ==="
docker compose -f infra/docker-compose.yml ps
