# Person 4 integration handoff

The integration uses the local `feature/person4-fresh` working tree at `2acaa8c7ce891d4ae9b04bbb21712987fd5e3364`.

## Fee quotes and runtime policy

Call `POST /payment-inquiries` with a service ID and its configured input fields. Electricity and water inquiries use the provider amount. Mobile top-up and internet quotes accept a caller-specified amount. The fee Strategy selects the fixed, percentage, tiered or promotional calculation and returns the amount, fee and total as exact decimal values. A promotion applies only to its configured biller and time window.

`POST /payments` calculates the current fee at initiation and stores that fee and the commission rate at hold creation. Subsequent settlement uses the stored values. The Admin-only `GET` and `PUT /admin/fee-policy` endpoints read and replace the active policy with a reason recorded in the audit log. An update applies immediately to new quotes and payments. Existing biller and service names select the fee category. A durable explicit catalogue category can be coordinated with Person 2 if the supported catalogue grows.

## Agent provisioning and customer approval

Public `POST /users` allows Customer accounts. An existing trusted Admin creates Agents through `POST /users/agents`. Initial Admin provisioning remains an operator action through the existing database setup. Use a strong `JWT_SECRET_KEY` outside the isolated demo and review privileged accounts from older environments before deploying.

An authenticated customer requests `POST /payment-authorizations` with the agent ID and the same service, amount and input fields that the agent will submit. Give the returned `authorization` and `idempotency_key` to the agent. The agent uses their normal session plus the `Payment-Authorization` and `Idempotency-Key` headers on `POST /payments`. The approval is valid for five minutes and binds the selected agent, customer's wallet, exact bill inputs, amount and approved total. The hold transaction rechecks the approval. If the fee rises above that total, a fresh approval is required. The customer's existing replay constraint permits one payment per approval. An Agent paying from their own wallet without delegation retains the existing payment path and earns no commission.

The shared completion transaction writes the charge and, when an agent is attributed and the stored fee is positive, the commission ledger and audit records. The unique payment constraint on commissions protects repeat completion. An authenticated payment replay also stays scoped to its request and credential headers in the existing idempotency middleware.

## Notifications, retry Command and reconciliation

`PaymentCompleted` and `PaymentFailed` continue to use the existing Redis publisher and `paylink-notifications` consumer group. The publisher includes the biller's failure reason if available. The receipt observer reads the committed payment and creates one delivery row per outcome and channel. The worker acknowledges after writing receipts and handles each channel independently. SMS fails through one initial attempt and three retries in the outage fixture. Push and optional Email continue to deliver through simulated providers. Notification and commission deduplication are enforced independently in PostgreSQL.

For payments attributed to an agent, TopUpNet callback settlement checks the provider's transaction status before completing or failing the payment. The callback records its duplicate marker after settlement returns successfully. The retry Command uses the same repository completion transaction and carries refusal reasons in its failure result. Its current CLI/test caller supplies the existing payment publisher callback.

Person 3 still owns automatic retry scheduling and reconciliation. The current integration test explicitly executes the Command after an API payment times out. Reconciliation has no integrated consumer in this working tree. Coordinating its result events remains a team task. Publishing to Redis is still best effort if Redis rejects an event, and commission posting runs in PostgreSQL as part of completion.

## Database and local verification

Run the existing base migrations before `person4.sql` on an empty database. For an existing baseline database, reapply the updated `person4.sql` before starting the updated API. The additive migration keeps existing payment rows and adds nullable attribution, rate and failure-reason columns plus the scoped approval table. The isolated verification database was `paylink_p4_integration_20261217`. It used existing local containers/images and a temporary Compose override.

## Reproduce HC-5 on the isolated stack

Run from the fresh clone in Windows CMD. The project uses fixed names for several baseline containers and standard ports. Check for conflicts first and use an empty verification volume when applying all migrations.

```bat
docker ps -a
set P4_SMS_DOWN=1
set P4_EMAIL=1
set P4_RETRY_SECONDS=1
docker compose -p paylink-p4-fresh up -d --wait db redis
for %F in (user.sql wallet_ledger.sql biller_catalog.sql payments.sql payments_rejected_status.sql concurrency_control.sql person4.sql) do docker compose -p paylink-p4-fresh exec -T db psql -v ON_ERROR_STOP=1 -U paylink_user -d paylink_db < app\core\migrations\%F
docker compose -p paylink-p4-fresh up --build -d
curl.exe -fsS http://127.0.0.1:8000/health
set P4_LIVE=1
set DATABASE_URL=postgresql://paylink_user:paylink_pass@127.0.0.1:5432/paylink_db
set JWT_SECRET_KEY=dev-only-secret-change-me
set REDIS_HOST=127.0.0.1
.venv\Scripts\python.exe -m pytest -q --cov=app.modules.fees --cov=app.modules.notifications --cov-report=term
```

Use `%%F` for a batch file. Once the base schema exists, omit the migration loop. To return the worker to its normal mock-provider behavior, set `P4_SMS_DOWN=0` and recreate just `notifications`.


## Verified results

The regression run with live tests enabled passed 173 tests, with zero failures and zero skips. Person 4 module statement coverage was 84%. Statement coverage across pricing, commissions, notification delivery and agent authorization was 90%. Coverage was collected in the host pytest process and does not instrument the Docker application and worker processes. Ruff, Compose configuration, health, fresh database migration and migration reapplication passed. The existing development JWT key and Starlette/httpx emitted warnings during the test run.
