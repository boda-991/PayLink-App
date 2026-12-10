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



## Deployment and rollback

- Every push runs CI: lint, tests with coverage, and Docker build.
- On `main`, if CI is green, a self-hosted runner on the team laptop runs `scripts/deploy.sh`.
- `deploy.sh` saves the running image as `paylink-app:previous`, builds and starts the new version with `docker compose`, then waits up to 60 seconds for the app health check.
- If the app is not healthy in time, `scripts/rollback.sh` restores the previous image automatically and the job is marked failed.
- Manual rollback: `bash scripts/rollback.sh`

### Requirements for the runner
- Docker Desktop running
- Runner started with `run.cmd` and showing "Listening for Jobs"
