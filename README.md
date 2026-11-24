# PayLink-App
A bill payment application that allows users to manage and pay their bills securely, track transactions, and handle payment failures and refunds.

# PayLink

## Requirements
- Git
- Docker Desktop

## Run
    git clone <repo-url>
    cd <repo-name>
    docker compose up --build

Open http://localhost:8000/health -> {"status":"ok"}

## Stop
    docker compose down

## Run tests (without Docker)
    python -m venv .venv
    source .venv/Scripts/activate
    pip install -r requirements.txt
    pytest -q
    ruff check .
