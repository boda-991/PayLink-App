# Person 3: DevOps, Refunds, Retries and Reconciliation

This document explains everything built in the Person 3 role, from the first Docker file to the reconciliation logic: what was built, why, where it lives in the repository, and what is still missing.

## 1. Map of the work

| Area | What it does | Where it lives |
|---|---|---|
| Docker and Compose | Starts the app, PostgreSQL and Redis with one command | `Dockerfile`, `docker-compose.yml` |
| CI pipeline | On every push: lint, tests with coverage, Docker build | `.github/workflows/ci.yml` |
| Local deployment | On `main`: deploys the stack, checks health, rolls back on failure | `scripts/deploy.sh`, `scripts/rollback.sh`, job `deploy` in `ci.yml` |
| Deployment comparison | Local vs virtual machine vs managed containers | `docs/deployment-comparison.md` |
| Refund | Returns held money for a failed payment, exactly once | `app/modules/payments/states.py`, `repository.py`, `service.py` |
| Retry Command | Asks the biller about an Unknown payment and settles it only on proof | `app/modules/payments/retries.py` |
| Reconciliation | Compares a biller settlement file with our payments and reports differences (hard case 7) | `app/modules/reconciliation/service.py` |

## 2. Phase 1: DevOps foundation

- **Application skeleton:** a FastAPI app with a `/health` endpoint and one test.
- **Docker:** the Dockerfile builds the app image; Compose starts the app and the database, and the app waits until the database is healthy.
- **CI:** GitHub Actions builds, lints with ruff and runs pytest on every push and pull request.
- **Workflow:** every change goes through a branch and a pull request, reviewed by a teammate.
- **Tag:** `phase-1` was created from `main` after the whole team merged, and the pipeline was green on the tag.

## 3. Phase 2: pipeline and local deployment

### 3.1 Coverage in the pipeline

The test step runs `pytest --cov=app --cov-report=term --cov-report=xml`, so every run prints a coverage table and writes `coverage.xml`. The brief asks for more than 70% on domain logic; the threshold can be enforced with `--cov-fail-under=70` once the final number is confirmed.

### 3.2 Health checks

Compose checks the database (`pg_isready`), Redis, and the app itself (a request to `/health`). The deploy script reads the app's health status, so a deployment is only successful when the app answers.

### 3.3 Automatic deployment with rollback

The job `deploy` runs only on a push to `main`, only after `build-test` passes, on a self-hosted runner on a team laptop.

1. `deploy.sh` tags the running image `paylink-app:previous`.
2. It builds and starts the new version with `docker compose up -d --build`.
3. It waits up to 60 seconds for the app to become healthy.
4. If it does not, `rollback.sh` tags `previous` as `latest` and restarts without building, and the job fails.

Manual rollback: `bash scripts/rollback.sh`. The runner must be started (`run.cmd`) and Docker Desktop must be running, otherwise the deploy job waits in the queue.

### 3.4 Deployment comparison

See `docs/deployment-comparison.md`: cost, scaling and risk of the local setup against a virtual machine and a managed container service.

## 4. Refund

### Problem

A payment that the biller refuses leaves the customer's money held. The money must return to the wallet, exactly once, and never for a payment whose outcome is unknown.

### Decision

The existing `fail_payment` released the hold itself. A separate refund would have returned the money a second time. The brief's state table separates the two steps (Failed, then the hold is released, then Refunded), so the responsibilities were split:

| Function | Does | Moves money |
|---|---|---|
| `fail_payment` | Sets the status to Failed | No |
| `refund_payment` | Releases what is still held and sets Refunded | Yes |

### How it stays safe

- The wallet and payment rows are locked before any change, in the same order everywhere (wallet first, then payment).
- Ledger lines and the status change are written in one transaction.
- `refund_payment` only moves the amount that is still held for that payment. A second call finds the payment already Refunded and does nothing.
- An Unknown payment can become Failed (when there is proof) but can never go straight to Refunded.
- The customer still receives `PaymentFailed`, followed by `PaymentRefunded`.

### Tests

`tests/test_refund_states.py` (allowed and forbidden transitions), `tests/test_refund_service.py` (the full path after a biller refusal) and the updated `tests/test_payment_ledger.py`.

## 5. Retry Command

### Problem

When a biller does not answer in time, the payment is Unknown and the money stays held. The brief asks for the payment to be re-queried after 1, 5 and 15 minutes.

### Design (Command pattern)

Each question to the biller is wrapped in `CheckPaymentStatusCommand` with one method, `execute()`:

| Biller answer | Action |
|---|---|
| Paid | Complete the payment, publish `PaymentCompleted` |
| Refused | Fail, then refund, publish `PaymentFailed` and `PaymentRefunded` |
| Pending or timeout | Do nothing, ask again later |
| Error talking to the biller | Do nothing. Money never moves without proof |

`RetryScheduler` decides which payments are due: at most three questions per payment, at 1, 5 and 15 minutes after creation, and never again after a payment is settled. It receives the current time as a parameter, so the tests do not wait for minutes.

### Tests

`tests/test_retry_command.py` and `tests/test_retry_scheduler.py`.

## 6. Reconciliation and hard case 7

`ReconciliationService.reconcile(entries, payments)` compares the biller's settlement entries with our payments:

| Biller file | Our payment | Result |
|---|---|---|
| Lists it | Unknown, same amount | Completed |
| Does not list it | Unknown | Failed, then refunded |
| Lists it | Unknown, different amount | Flagged, nothing changed |
| Lists it | **Failed or Refunded** (hard case 7) | **Flagged for support, nothing changed** |
| Does not list it | Completed | Flagged |
| Lists a reference we do not know | none | Flagged |

Contradictions are never corrected automatically, because the customer may already have their money back. Support reviews the report.

Tests: `tests/test_reconciliation.py`.

## 7. Evidence of test-first work

The commit history on the feature branches shows the failing test first, then the code. For example:

1. `Test: refund rules, written first and failing`
2. `Refund failed payments: release the hold only in refund_payment`
3. `Test: retry command resolves Unknown payments, written first`
4. `Add CheckPaymentStatusCommand for Unknown payments`
5. `Test: reconciliation incl. hard case 7, written first`
6. `Add ReconciliationService with hard case 7`

## 8. Patterns and hard cases

| Pattern | Folder |
|---|---|
| Command (retries) | `app/modules/payments/retries.py` |
| State (payment life cycle, used by refund) | `app/modules/payments/states.py` |

| Hard case | Covered by |
|---|---|
| 2: biller too slow | Payment becomes Unknown and money stays held; resolved by the Command or reconciliation |
| 3: biller refuses | Failed, then refunded, customer notified |
| 7: settlement lists a Failed payment | `test_reconciliation.py`: flagged only |

## 9. Corrections to AI output (for the prompt log)

| What the AI got wrong | How it was caught | Fix |
|---|---|---|
| Used `shell: bash` in the deploy job; on Windows it picked WSL bash and failed on paths | Failed deploy run | Run Git Bash by its full path from PowerShell |
| The deploy step was blocked by the PowerShell execution policy | Error in the runner log | Allowed local scripts for the current user |
| First refund design would have returned money twice (`fail_payment` already released the hold) | Reading the existing code before writing | Split the responsibilities between `fail_payment` and `refund_payment` |
| Planned to add a `payment_status` function and a mock endpoint that a teammate had already built | Checked `origin/main` before merging | Dropped the duplicate work and adapted the Command to `transaction_status` |
| Edited the import block of `retries.py` and left it broken | Ruff syntax error in the pipeline | Replaced the whole file |
| Local ruff said "All checks passed" while the pipeline failed | Ruff cache | Run `ruff check . --no-cache` |

## 10. Known limits

- The retry scheduler and the reconciliation service are tested logic. Running them inside the application (a background loop for Unknown payments, reading a real settlement file, a nightly job) is not wired yet.
- Retry attempts are kept in memory and restart from zero if the app restarts. The schedule is measured from payment creation, not from the moment the payment became Unknown.
- The repository SQL of `refund_payment` is covered by tests with a fake repository; it needs a run against a real database (manual check through `/docs`, or an integration test).
- The self-hosted runner must be running for the deploy job to execute.

## 11. How to run and test

```bash
docker compose up --build        # run the stack
export JWT_SECRET_KEY=local-test-secret
pytest -q                        # run the tests
pytest --cov=app --cov-report=term-missing
ruff check . --no-cache          # lint
```
