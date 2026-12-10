Concurrency control in PayLink
Decision
We use locking, not application-level timestamp ordering.
PostgreSQL already gives every transaction a snapshot. Writing our
own read/write timestamps in Python would add abort-and-retry logic,
clock problems, and more code to explain, while the dangerous
operation is small and clear: two requests changing the money of
one wallet at the same time. A row lock on that wallet serialises
exactly those requests and lets different wallets run in parallel.
The three problems
1. Lost update
Classic form: two transactions read balance 500, both write a new
balance, and one write overwrites the other.
PayLink has no balance column to overwrite (FR-5). Every movement is
an appended ledger entry and the balance is SUM(amount), so a
top-up and a hold cannot overwrite each other.
The remaining lost-update risk is read-check-write: two payments
both read available = 500, both pass the check for 400, and both
hold. create_and_hold prevents this by locking the wallet row
FOR UPDATE before summing the ledger. The second payment
waits, then sums again after the first commit and is rejected for
insufficient funds. This is hard case HC-4: one succeeds, the
other is rejected, and the balance never goes negative.
The same pattern is applied to every money writer:
Operation
Lock taken before writing
Payment hold
wallet FOR UPDATE, then user/service/biller FOR SHARE
Top-up
wallet FOR UPDATE
Complete / fail / unknown
wallet FOR UPDATE, then payment FOR UPDATE
Biller service update
service FOR UPDATE, then merged min/max revalidated
Complete and fail also re-check the payment status after locking,
so a payment is charged or released exactly once even if two
callbacks arrive together.
2. Dirty read
A dirty read sees another transaction's uncommitted data.
PostgreSQL READ COMMITTED never allows this, and the money
transactions now set it explicitly:
SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
So a balance check never counts a top-up or release that might
still roll back.
3. Unrepeatable read
Under READ COMMITTED, each statement sees a new snapshot, so two
reads in one transaction can disagree. That is acceptable for the
short money transactions because the wallet lock stops other money
writers for that wallet while the check and write happen.
For read-only work that uses several queries (balance, history,
biller catalogue with services and input fields), the transaction
uses one snapshot:
SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
Repeated reads inside that transaction return the same data.
One more unrepeatable-read trap was validation before the hold:
the service could be disabled, its limits changed, or the customer
blocked between PaymentService checking and the hold being
written. create_and_hold therefore repeats those checks inside
the transaction with FOR SHARE locks, which block the conflicting
update until the hold commits or rolls back.
Lock order (deadlock prevention)
Every transaction locks in the same order:
Wallet row.
Payment row, or user/service/biller rows.
No code locks a payment first and a wallet second. With one global
order, two transactions cannot wait on each other in a circle.
Duplicate requests
Locking alone does not stop a repeated request, so idempotency is
checked inside the wallet lock:
Payments: after locking the wallet, an existing
  (customer_id, idempotency_key) returns the original payment
  and the biller is not called again. Reusing the key with a
  different request hash returns 409.
Top-ups: concurrency_control.sql adds the same key/hash columns
  and a unique index, and the repeat check happens after the
  wallet lock.
The cache middleware is now only a fast path; the database is the
guarantee.
HC-4 walkthrough
Available balance 500. Two payments of 400 arrive together.
Payment A locks the wallet, sums available = 500, holds 400,
   commits. Available is now 100, held is 400.
Payment B was waiting on the wallet lock. It now sums
   available = 100, which is below 400, so it is rejected and no
   ledger entry is written.
Final state: available 100, held 400, never negative.
What this does not claim
Daily-limit and velocity checks (BR-01, BR-08) are not built yet.
  When they are, their count-and-decide step must run inside the
  same wallet lock, or two payments can both pass the limit.
A balance read and a later history read are two transactions, so
  they can legitimately show different moments. Each one is
  internally consistent.