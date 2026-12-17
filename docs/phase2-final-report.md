# PayLink Phase 2 report draft

The 2026-12-17 review uses `2acaa8c` on main. This draft consolidates available repository evidence and records the Person 4 deliverables. Final team evidence and PDF submission are pending.

## Architecture and pipeline

The layered FastAPI monolith calls payment, wallet, catalogue and biller components directly. PostgreSQL stores ledger entries, payments and the P4 tables. Redis Streams carries payment outcomes to the separately built notification worker. The architecture and quality analysis are in [the ADR directory](adr). The existing GitHub Actions workflow runs Ruff, pytest/coverage and Docker build. Main push deployment uses the self-hosted runner, Compose, health check and rollback documented in [the README](../README.md). [Deployment comparison](deployment-comparison.md).

## Person 4 pattern catalogue

| Pattern | Folder | Evidence |
| --- | --- | --- |
| Strategy | `app/modules/fees/` | `tests/test_p4_pricing.py` |
| Observer | `app/modules/notifications/` | `tests/test_p4_delivery.py`, `tests/test_p4_stack.py` |

**Strategy.** In the baseline `app/modules/payments/service.py`, `_calculate_fee` checks fragments in biller and service names and contains numeric pricing constants. The submitted prompt asks to "Use the Strategy Pattern for fee calculation" and "Store business-rule values in configuration, not hardcoded calculation logic." The AI implementation introduced four pricing algorithms, a fee quote with its rate snapshot, and TOML defaults with a PostgreSQL policy override. One error in the first suggestion was using an ordinary ValueError for float inputs, triggering Ruff TRY004. The final validator raises a Pydantic validation error for non-exact input. This lets the calculation switch pricing algorithms based on the configured service category. The local integration now calls the Strategy implementation in bill inquiry and payment initiation. It snapshots the applicable fee and commission rate and exposes the Admin-only runtime fee policy API.

**Observer.** At the reviewed baseline, `PaymentService._publish` sent results through `app/core/events.py`. There was no notification implementation or earlier P4 observer to refactor. The prompt asks that notifications "react to payment outcome events without coupling payment processing directly to individual notification channels." The AI implementation added a Redis consumer, a receipt observer that creates delivery rows and an independent database-backed retry loop. The shared PostgreSQL completion transaction now calls the commission function and records the audit entry. The Redis consumer remains responsible for receipts. Slow delivery is simulated per channel; worker progress and individual channels are separate from payment state. SMS and Push are standard and Email is configurable.

## Other team evidence available in the baseline

- Person 1's state handling, ledger behavior and concurrency evidence are represented in `app/modules/payments/states.py`, `tests/test_payment_ledger.py` and `docs/concurrency-control.md`.
- Person 2's adapters and factory are in `app/modules/biller_integration/`. The ElectroCo v2 change commit `f928fc1` lists `app/modules/biller_integration/electroco.py`, `mock_billers/electroco.py` and `tests/test_electroco_v2.py`. The v2 implementation leaves other modules outside that commit. The provider status-lookup commit was merged through `6f93db5`.
- Person 3's deployment comparison, deployment/rollback scripts and retry Command are present. PR #27 added `app/modules/payments/retries.py` and its unit tests. The Command accepts the existing publisher callback, and the P4 live test passes it explicitly. A reconciliation consumer and HC-7 result were absent in the reviewed revision. The final team pattern review, actual team deployment evidence, three-feature TDD commit evidence, domain-wide pipeline coverage, load test, lead names and video are pending their owners.

## Tests and AI evidence

The final integration uses existing authentication, Admin-only Agent provisioning and a payment-specific approval stored in PostgreSQL. A customer approves an authenticated agent, bill inputs, cash amount and total. The payment transaction verifies the record before moving funds. The shared completion path automatically credits the stored agent for direct confirmation, verified TopUpNet callbacks and later confirmations through the retry Command. The expiry and total ceiling prevent a new or more expensive debit using the same approval.

HC-5 used the payment API, mock ElectroCo, PostgreSQL, Redis and a running worker. The completed payment kept one charge and fee. SMS became Undelivered after four attempts, while Push and Email succeeded. Replay did not duplicate receipts. A real slow ElectroCo payment became Unknown, and running the Command twice resulted in one commission and one set of receipts. The administrator policy update, selected-biller promotion, fixed fees, mobile minimum, tier boundary and failure reason were checked through the application. Automatic retry scheduling and reconciliation remain team responsibilities.

The isolated final regression run passed 173 tests with zero failures and zero skips. Person 4 module statement coverage was 84%, and the covered domain subset (pricing, commission, delivery and agent authorization) was 90%. The coverage report is for the host pytest process. Ruff, Compose validation, health, fresh migrations and P4 migration reapplication passed. Simulated providers were used for notifications. This run is independent of the team pipeline coverage and deployment evidence.

The [canonical prompt log](prompt-log.md) keeps the genuine existing team entries and the P4 review. The first P4 pricing test failed with a missing package before the new code existed. The implementation then passed the pricing suite. The agent identity handoff, missing failure detail and publisher reliability limit were found by reviewing the actual GitHub baseline. See the [integration handoff](person4-handoff.md) for verified dependencies and startup commands.
