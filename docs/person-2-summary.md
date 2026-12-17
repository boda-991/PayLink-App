Person 2 Summary — Billers 
What I built
Three mock biller APIs that simulate the real companies:
ElectroCo (electricity, REST/JSON, fast, inquiry by meter number, immediate confirmation)
AquaCo (water, SOAP-style XML, slower at 2–4 seconds, its own field names and error codes, rejects payments above the bill amount)
TopUpNet (mobile top-up, REST/JSON, asynchronous: replies accepted first, then sends a callback with success or failed)
The biller integration layer: one adapter per biller behind a common interface, plus a factory that picks the right adapter by biller name.
Wired the adapters into PaymentService, replacing the temporary biller simulation.
TopUpNet callback endpoint (POST /billers/topupnet/callback) that settles the payment when the callback arrives, with duplicate protection.
The three mock billers as Docker Compose services (ports 8001–8003), so one docker compose up starts the app, the database, and the mock billers. The adapter factory reads biller URLs from environment variables with localhost fallbacks.
ElectroCo API v2 migration: new field names, amounts in piasters instead of pounds, and HMAC-SHA256 signed requests. Only the ElectroCo mock and adapter changed; the rest of the system did not.
Transaction status lookup for reconciliation: each mock stores its transactions by reference and answers a status endpoint, and every adapter exposes transaction_status(reference). An unknown or missing transaction stays TIMEOUT, so the funds remain held instead of being refunded by mistake.
Design patterns
Adapter: each biller's protocol (REST/JSON, SOAP/XML, async callback) is translated into one common interface and one set of outcomes: PAID, REFUSED, TIMEOUT, ACCEPTED.
Factory: BillerAdapterFactory returns the right adapter for a biller name, so adding a new biller means a new adapter plus one factory branch.
Hard cases
#2 ElectroCo takes 12 seconds: the adapter times out after 10 seconds, the payment becomes unknown, and the money stays held.
#3 AquaCo refuses with an error code: the payment becomes failed, the hold is released, and the customer is refunded with a clear reason.
#6 TopUpNet callback arrives twice with success: the payment settles once; the duplicate callback is ignored.
#8 New biller added: only a new adapter and one factory branch are needed. A biller with no adapter is rejected before any money is held.
Tests
Mock biller tests, adapter tests, factory tests, callback tests, and integration tests for the hard cases.
9 ElectroCo API v2 tests; the existing adapter tests passed unchanged, which proves the v2 change stayed inside the ElectroCo integration.
10 transaction-status tests; the last related run was 65 passed with Ruff clean.
Verified live on 2026-12-17 against the full Docker stack: a completed ElectroCo payment, an unknown payment with funds held (slow ElectroCo), a refunded AquaCo payment (refusal), a TopUpNet top-up charged once despite a duplicate callback, and an unknown biller rejected before any hold.
Prompt log
My prompt log entries are in docs/prompt-log.md.
Status
Nothing is missing from my side. My work is merged into main and deployed.
