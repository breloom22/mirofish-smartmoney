#!/bin/bash
# MiroFish Smart Money — Deployment Script for AWS Lightsail (Ubuntu)
set -e

PROJECT_DIR="/home/ubuntu/mirofish-smartmoney"
cd "$PROJECT_DIR"

echo "=== MiroFish Smart Money Setup ==="

# 1. Docker + Docker Compose
echo "[1/6] Checking Docker..."
if ! command -v docker &> /dev/null; then
    echo "Installing Docker..."
    curl -fsSL https://get.docker.com | sh
    sudo usermod -aG docker ubuntu
    echo "Docker installed. Please re-login and re-run this script."
    exit 0
fi

# 2. Start Neo4j + Graphiti
echo "[2/6] Starting Neo4j + Graphiti..."
docker compose -f deploy/docker-compose.graphiti.yml up -d
echo "Waiting for Neo4j health check..."
timeout 60 bash -c 'until docker inspect --format="{{.State.Health.Status}}" mirofish-neo4j 2>/dev/null | grep -q healthy; do sleep 2; done'
echo "Neo4j is healthy."

# 3. Python environment
echo "[3/6] Setting up Python environment..."
if [ ! -d "backend/.venv" ]; then
    python3 -m venv backend/.venv
fi
source backend/.venv/bin/activate
pip install --upgrade pip
pip install -r backend/requirements.txt
pip install apscheduler yfinance jinja2 pydantic requests python-dotenv

# 4. Create directories
echo "[4/6] Creating directories..."
mkdir -p data signals logs simulations

# 5. Check .env
echo "[5/6] Checking environment..."
if [ ! -f "backend/.env" ]; then
    echo "ERROR: backend/.env not found. Create it with API keys."
    echo "Required: OPENAI_API_KEY, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL_NAME"
    exit 1
fi

# Verify keys are set
source backend/.env
if [ -z "$OPENAI_API_KEY" ]; then
    echo "WARNING: OPENAI_API_KEY not set (required for embeddings)"
fi
if [ -z "$LLM_API_KEY" ]; then
    echo "WARNING: LLM_API_KEY not set (required for simulations)"
fi

# 6. Install systemd service
echo "[6/6] Installing systemd service..."
sudo cp deploy/mirofish-smartmoney.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable mirofish-smartmoney
sudo systemctl start mirofish-smartmoney

echo ""
echo "=== Setup Complete ==="
echo "Service status: sudo systemctl status mirofish-smartmoney"
echo "Logs: sudo journalctl -u mirofish-smartmoney -f"
echo "Health check: python -m monitoring.health_check"
