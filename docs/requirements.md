PayLink – Bill Payment and Digital Wallet Backend
Phase 1 – Requirements Document

Software Engineering – Year Work Project

University: Cairo University
Faculty: Faculty of Computers and Artificial Intelligence
Department: Information Systems

Team Member	Student ID
Maya Mohamed	20242259
Abdelrahman Gamal	20240296
Malak Sayed	20231247
Mahmoud Abdelaziz	20230603

Version 1.1 · November 2026

<!-- PAGEBREAK -->
Contents
<!-- TOC -->
1. Introduction
1.1 Problem Summary

PayLink is a company in Egypt, comparable to Fawry or Vodafone Cash, through which customers pay utility bills (electricity, water, mobile top-up and internet) from a digital wallet. Customers pay through a mobile app or through agents, who are small shops with a PayLink terminal. PayLink earns revenue from a service fee on each payment and pays commission to agents.

PayLink holds customers' money, and every payment passes through an external biller that can be slow, can answer differently, or can fail to answer at all. If a payment is charged twice, or charged although the biller never received it, the company loses trust and money and may face regulators. Management therefore needs a backend that is correct with money, easy to extend with new billers, and able to handle the busiest day of the month.

1.2 Purpose and Scope

PayLink is a backend system that lets customers pay bills from a wallet. It manages wallets and ledger entries, a catalogue of billers, the payment life cycle, fees and agent commissions, fraud checks, notifications and nightly reconciliation. These responsibilities are split into eight modules: Accounts and Wallet, Biller Catalog, Payment Processing, Biller Integration, Fees and Commissions, Notifications, Fraud Checks and Reconciliation.

The following boundaries are set by the brief:

Billers are mock servers that follow the instructors' contract; card top-ups are simulated.
A simple web page or command-line client is sufficient as a user interface; the backend is the assessed product.
This document is the Phase 1 requirements pack. The system is built in Phase 2.
1.3 Document Conventions
Item	Convention
Identifiers	FR-n keeps the numbering of the brief, with one user story per requirement. NFR-n non-functional requirement; BR-n business rule; AMB-n ambiguity or decision (Section 7); HC-n hard case of the brief (Appendix A).
Priorities	Must: mandatory and not removable. Should: important, planned unless time forces deferral. Could: desirable, built if time permits.
Source marking	Content without a tag is stated in the brief. A tag such as [AMB-03] marks a criterion that depends on an assumption or open question in Section 7.
Currency	All amounts are in Egyptian pounds (EGP).
2. Stakeholders
Stakeholder	Role and interest
Customer	Primary user. Registers, tops up the wallet, inquires about and pays bills, and views balance and history. Expects fast payments and never being charged twice.
Agent	Operates a PayLink terminal in a shop. Pays bills on behalf of customers and earns commission on completed payments.
Support employee	Investigates payments by reference, blocks and unblocks accounts, approves refunds and reviews reconciliation differences.
Administrator	Manages billers and services, edits fee and limit values, views daily totals and manages verification levels [AMB-01].
PayLink management	Business owner. Requires a backend that is correct with money, easy to extend with new billers and ready for peak load.
Billers (ElectroCo, AquaCo, TopUpNet, NetCo)	External systems that issue bills, receive payments and send settlement files. Each uses a different protocol and behaviour (Section 6.3).
Notification providers	External SMS, email and push services. They may be unavailable, and the system must tolerate this.
Regulators	Oversee the handling of customers' money; PayLink must be able to demonstrate correct and auditable payments.
3. Functional Requirements and Acceptance Criteria

Each of the 28 functional requirements of the brief is written as one user story. Priorities are those given in the brief. Each scenario follows the Given / When / Then form; numeric values are defined in Section 6.

3.1 Accounts and Wallet
ID	User story	Priority	Acceptance criteria
FR-1	As a customer, I want to register and receive a basic verification level, so that I can start using a wallet.	Must	1) Given a person without a PayLink account, When they submit valid registration details [AMB-01], Then a customer account and wallet are created with zero available and zero held balance, and the verification level is Basic.
2) Given a newly registered customer, When the account is read, Then the verification level is Basic and the daily limit that applies is 5,000 EGP (BR-01).
3) Given registration details with a missing required field, When they are submitted, Then the request is rejected with a validation error and no account is created.
FR-2	As a customer, I want to be upgraded to Verified, so that my payment limits are raised.	Should	1) Given a Basic customer, When an administrator upgrades the account [AMB-01], Then the level becomes Verified and the upgrade is written to the audit log.
2) Given a Verified customer who has already paid 6,000 EGP today, When they submit a valid payment of 500 EGP, Then it is not rejected for the daily limit, because the Verified limit is 30,000 EGP.
FR-3	As a customer, I want to view my wallet balance (available and held) and my transaction history, so that I know where my money is.	Must	1) Given a wallet with 1,000.00 EGP available and a payment of 352.50 EGP in FundsHeld, When the customer views the balance, Then it shows 647.50 EGP available and 352.50 EGP held.
2) Given a customer with top-ups and payments, When they request their history [AMB-10], Then each ledger movement is listed with type, amount, date and time, and payment reference, newest first.
FR-4	As a customer, I want to top up my wallet by simulated card or agent cash, so that I have funds to pay bills.	Must	1) Given a customer with a wallet, When they top up 500 EGP by simulated card [AMB-04], Then the available balance increases by 500 EGP and a top-up ledger entry is created.
2) Given a customer, When an agent records a cash top-up of 200 EGP for that wallet, Then the available balance increases by 200 EGP and the ledger entry identifies the agent.
3) Given a top-up request with a zero or negative amount, When it is submitted, Then it is rejected and the balance is unchanged.
FR-5	As PayLink management, I want every balance change to create a ledger entry and every balance to be computed from the ledger, so that balances can always be explained.	Must	1) Given any operation that moves money (top-up, hold, release, final charge, fee, commission, refund), When it completes, Then at least one ledger entry exists for it and no balance is overwritten directly (BR-12).
2) Given a wallet with ledger entries, When its balance is calculated, Then the available and held balances equal the sums of the corresponding entries.
3.2 Biller Catalog
ID	User story	Priority	Acceptance criteria
FR-6	As an administrator, I want to add, edit and disable billers and services, so that the catalogue reflects what customers can pay.	Must	1) Given an administrator, When they add a biller with a service, its required input fields and its minimum and maximum amounts, Then the service is stored as active and appears in the catalogue.
2) Given an active service, When the administrator edits its minimum or maximum amount, Then the new values apply to payments initiated afterwards [AMB-02] and the change is audit-logged.
3) Given a disabled service, When a customer tries to pay it, Then the request is refused with a clear reason and no funds are held.
FR-7	As a customer, I want to see the list of billers and the input fields each requires, so that I know what to enter.	Must	1) Given active billers in the catalogue, When a customer requests the list, Then each active biller and service is returned with its required input fields (for example a meter number for electricity or a phone number for mobile top-up).
2) Given a disabled biller or service, When a customer requests the list, Then it is not offered as payable.
3.3 Payment Processing
ID	User story	Priority	Acceptance criteria
FR-8	As a customer, I want to run a bill inquiry and see the amount, fee and total before paying, so that I know what I will be charged.	Must	1) Given an active ElectroCo service and a meter number with a 350.00 EGP bill, When the customer runs an inquiry, Then the response shows amount 350.00 EGP, fee 2.50 EGP and total 352.50 EGP.
2) Given a biller that answers with an error (for example an unknown meter number), When the inquiry is run, Then the customer receives a clear error and no payment or hold is created.
FR-9	As a customer, I want to pay a bill from my wallet, so that I do not have to queue at the biller's office.	Must	1) Given a customer with 1,000.00 EGP available and an inquired bill with a total of 352.50 EGP, When they submit the payment with an idempotency key, Then the fraud checks pass, the total is held, the request is sent to the biller with a unique reference, and on confirmation the payment is Completed and the hold becomes the final charge.
2) Given an available balance below the payment total, When the customer submits the payment, Then the payment is Rejected with an insufficient-funds reason and the biller is not called.
FR-10	As a customer, I want a repeated request with the same idempotency key to return the original result, so that a slow network never charges me twice.	Must	1) Given a payment submitted with key K that has been processed, When the same request with key K arrives again (HC-1), Then no new payment or charge is created and the original result is returned.
2) Given two requests with the same key K that arrive at the same moment, When both are processed, Then exactly one payment exists.
3) Given a request that reuses key K with a different payload [AMB-09], When it is submitted, Then it is rejected as a conflict and nothing is charged.
FR-11	As PayLink management, I want every payment to follow the life cycle of Section 6.2 and no other transitions, so that payment states can be trusted.	Must	1) Given a payment in any state, When an event listed in Section 6.2 occurs (for example, SentToBiller and the biller confirms), Then the payment moves to the listed target state (Completed).
2) Given a payment in any state, When an event that is not listed occurs (for example, Initiated to Completed), Then the transition is refused and the state is unchanged.
3) Given a payment in a final state (Completed, Rejected or Refunded), When any event arrives, Then the state is unchanged.
FR-12	As a customer, I want my funds held before the biller is called and released if the payment fails, so that I never lose money on a failed payment.	Must	1) Given an Initiated payment that passes the fraud checks and has sufficient funds, When funds are held, Then the total moves from available to held balance before the biller is called and the state is FundsHeld.
2) Given a SentToBiller payment, When AquaCo refuses it with an error code (HC-3), Then the payment becomes Failed, the hold is released to the available balance and the payment becomes Refunded.
3) Given two simultaneous payments from one wallet whose balance covers only one (HC-4), When both are processed, Then one is held, the other is Rejected, and the balance never becomes negative.
FR-13	As a customer, I want a payment that times out to become Unknown and be re-queried, so that I am neither charged wrongly nor refunded wrongly.	Must	1) Given ElectroCo takes 12 seconds to answer (HC-2), When the 10-second timeout (BR-09) expires, Then the payment becomes Unknown, the funds stay held and the response tells the customer that the payment is being processed [AMB-08].
2) Given an Unknown payment, When the retry schedule runs, Then the biller is re-queried after 1, 5 and 15 minutes at most [AMB-06]; a confirmation makes the payment Completed, and a refusal makes it Failed and then Refunded.
3) Given an Unknown payment whose three re-queries give no definite answer, When the retries are exhausted, Then the payment stays Unknown with funds held until reconciliation, and is never refunded automatically.
FR-14	As PayLink, I want to accept asynchronous callbacks from TopUpNet and ignore duplicates, so that top-ups are completed exactly once.	Must	1) Given a TopUpNet payment that the biller has accepted and not yet confirmed [AMB-06], When TopUpNet calls the callback URL with "success", Then the payment becomes Completed.
2) Given the same payment, When the callback reports "failed", Then the payment becomes Failed, the hold is released and the payment becomes Refunded.
3) Given a Completed payment, When TopUpNet sends a second "success" callback (HC-6), Then the payment stays Completed once, no second charge or commission is created, and the duplicate is ignored and logged.
FR-15	As PayLink management, I want at least three billers with different formats (ElectroCo, AquaCo, TopUpNet), so that the design is proven against real variety. NetCo batch is optional.	Must	1) Given ElectroCo (REST/JSON), AquaCo (SOAP-style XML) and TopUpNet (asynchronous REST/JSON), When a payment is made to each, Then it completes through that biller's own adapter and no other module contains biller-specific format handling.
2) Given an AquaCo payment above the bill amount, When AquaCo rejects it, Then the payment becomes Failed and the hold is released.
3) Given a new biller must be added (HC-8), When its integration and configuration are added, Then the code of existing modules is unchanged.
4) Optional (NetCo): Given NetCo payments for one day, When the daily batch runs, Then PayLink uploads one batch file and applies the result file received the next morning [AMB-06].
3.4 Fees, Commissions and Fraud Controls
ID	User story	Priority	Acceptance criteria
FR-16	As PayLink management, I want fees to follow the rules of Section 6.4, including the promotion period, so that revenue is calculated correctly.	Must	1) Given an electricity or water bill of 350.00 EGP, When the fee is calculated, Then it is 2.50 EGP (BR-03).
2) Given mobile top-ups of 100.00 EGP and 40.00 EGP, When the fee is calculated, Then it is 1.50 EGP and 1.00 EGP respectively, the second being the minimum fee (BR-04) [AMB-07].
3) Given internet bills of 200.00 EGP and 500.00 EGP, When the fee is calculated, Then it is 2.00 EGP and 4.00 EGP (BR-05) [AMB-07].
4) Given a promotion on one biller with configured start and end dates [AMB-07], When a payment to that biller is initiated within the period, Then the fee is 0.00 EGP; outside the period the normal fee applies.
FR-17	As an agent, I want to pay on behalf of a customer and earn commission, so that I am rewarded for serving customers at my terminal.	Should	1) Given an agent and a customer wallet with sufficient funds [AMB-04], When the agent pays a 350.00 EGP electricity bill for the customer, Then the payment is recorded as agent-initiated and follows the normal payment flow.
2) Given an agent-initiated payment with a fee of 2.50 EGP, When it becomes Completed, Then the agent's wallet is credited 1.00 EGP (40% of the fee, BR-07) and a ledger entry records it.
3) Given an agent-initiated payment, When it ends Rejected or Failed, Then no commission is credited.
FR-18	As PayLink management, I want payments above the single-payment limit or the daily limit to be rejected with a clear reason, so that exposure is controlled.	Must	1) Given a payment of 4.00 EGP or of 10,001.00 EGP [AMB-02], When it is submitted, Then it is Rejected with a reason naming the minimum (5 EGP) or the maximum (10,000 EGP) (BR-02).
2) Given a Basic customer who has paid 4,800 EGP today [AMB-02], When they submit a payment of 300 EGP, Then it is Rejected with a reason naming the daily limit of 5,000 EGP.
3) Given any Rejected payment, When the rejection is recorded, Then no funds are held and the biller is not called.
FR-19	As PayLink management, I want more than 5 payments in 60 seconds to block the account for 10 minutes, so that abnormal activity is stopped.	Should	1) Given an account with 5 payments in the last 60 seconds [AMB-03], When a sixth payment is submitted, Then it is Rejected and the account is blocked for 10 minutes.
2) Given an account blocked by this rule, When a payment is submitted within the 10 minutes, Then it is Rejected with an account-blocked reason.
3) Given the 10 minutes have passed, When a payment is submitted, Then it is evaluated by the normal rules.
3.5 Support, Notifications and Administration
ID	User story	Priority	Acceptance criteria
FR-20	As a support employee, I want to search a payment by reference and see its full history, so that I can investigate customer complaints.	Must	1) Given an existing payment reference [AMB-10], When a support employee searches for it, Then the payment is returned with its current state, amount, fee, biller, and every state transition and ledger entry with time stamps.
2) Given a reference that does not exist, When it is searched, Then a not-found result is returned.
FR-21	As a support employee, I want to block and unblock an account, so that I can stop suspicious use and restore normal use.	Should	1) Given an active account, When a support employee blocks it, Then new payments from it are Rejected with an account-blocked reason [AMB-03] and the action is audit-logged with who, when and why.
2) Given a blocked account, When a support employee unblocks it, Then payments are accepted again and the action is audit-logged.
FR-22	As a customer, I want an SMS and a push message on completion and on failure of a payment, so that I always know the outcome.	Must	1) Given a payment that becomes Completed, When the outcome is recorded, Then an SMS and a push notification containing the payment reference and total are sent to the customer.
2) Given a payment that becomes Failed (HC-3), When the outcome is recorded, Then an SMS and a push notification giving a clear reason are sent to the customer [AMB-08].
FR-23	As PayLink management, I want failed notifications retried 3 times and then marked undelivered, so that temporary provider outages do not lose messages.	Should	1) Given the SMS provider is down when a payment completes (HC-5), When sending fails, Then the payment remains Completed and the sending is retried 3 times (BR-11) [AMB-08].
2) Given all 3 retries fail, When the last retry ends, Then the notification is marked undelivered and the failure is recorded.
3) Given a retry succeeds, When the provider accepts the message, Then it is marked delivered and no further retries occur.
FR-24	As an administrator, I want to edit fee and limit values without redeploying, so that rules can change without a release.	Should	1) Given a running system, When an administrator changes a configured value such as the Verified daily limit [AMB-09], Then the next payment uses the new value without restart or redeployment.
2) Given an administrator who changes a fee value, When a customer then runs a bill inquiry, Then the new fee is shown.
3) Given an invalid value (negative or non-numeric), When it is submitted, Then it is rejected and the existing value is kept.
FR-25	As PayLink management, I want every money movement and admin action written to an audit log, so that any change can be traced to who, when and why.	Must	1) Given any money movement (top-up, hold, release, charge, fee, commission), When it occurs [AMB-10], Then an audit record is written with who, when and why.
2) Given an administrative action (catalogue change, configuration change, verification upgrade, block or unblock, refund approval), When it is performed, Then an audit record is written with the actor, time, action and affected entity.
3.6 Reconciliation, Refunds and Reporting
ID	User story	Priority	Acceptance criteria
FR-26	As a support employee, I want a daily reconciliation report from the biller's settlement file, so that differences between PayLink and the biller are found.	Should	1) Given a settlement file from a biller, When nightly reconciliation runs [AMB-10], Then each listed payment is compared with PayLink's records and every difference appears in the report.
2) Given a settlement file that lists a payment PayLink holds as Failed (HC-7), When reconciliation runs, Then the difference is flagged for support review and the payment state is not changed automatically.
3) Given an Unknown payment, When reconciliation runs, Then it becomes Completed if the file lists it and Failed if the file does not, and a failed payment is then refunded (Section 6.2).
4) Given no differences, When the report is produced, Then it states that zero differences were found.
FR-27	As a customer, I want to request a refund of a completed payment, so that I can recover money for a payment I dispute. Support approves it.	Could	1) Given a Completed payment, When the customer requests a refund [AMB-05], Then a refund request is recorded as pending support approval and no money moves.
2) Given a pending request, When a support employee approves it, Then the approved amount is returned to the wallet through ledger entries and the approval is audit-logged.
3) Given a pending request, When a support employee declines it, Then no money moves and the request is closed with a reason.
FR-28	As an administrator, I want to view daily totals of payments, fees earned, commissions paid and failures per biller, so that I can monitor the business.	Could	1) Given payments made on a day [AMB-02], When the administrator requests that day's totals, Then the report shows the number and value of payments, fees earned, commissions paid and failures per biller.
2) Given a day without payments, When the totals are requested, Then all values are zero.
4. Non-Functional Requirements
4.1 Quality Targets

The targets are those expected by the brief. Tests or reports must show the measured number; verification evidence is produced in Phase 2.

ID	Quality	Measurable target	Verification	Priority
NFR-1	Correctness	Zero double charges and zero negative balances in the concurrency and duplicate tests.	Concurrency test (HC-4) and duplicate-request tests (HC-1, HC-6); the count of double charges and negative balances is reported.	Must
NFR-2	Performance	100 payments per second sustained for 1 minute against the mock billers.	Load test reporting the achieved rate over 60 seconds (see Note 1).	Should
NFR-3	Resilience	A biller outage does not stop payments to other billers.	Test with one mock biller failing while payments to the other billers continue to complete.	Must
NFR-4	Modifiability	Adding a biller touches only the Biller Integration module and configuration.	Test for HC-8; the change set lists only integration and configuration files.	Must
NFR-5	Auditability	100% of money movements have an audit record with who, when and why.	Test comparing the number of money movements with the number of audit records.	Must
NFR-6	Testability	At least 70% line coverage on domain logic, measured in CI.	Coverage report produced by the CI pipeline (see Note 2).	Must

Note 1 (NFR-2, performance test). The brief states no pass criteria for "sustained". The test passes when 6,000 payments (100 per second for 60 seconds) are processed without server errors and NFR-1 still holds. No latency target is set, as none is given.

Note 2 (NFR-6, code coverage). "Domain logic" is not defined in the brief. Domain and application-service code of all modules is measured; controllers, configuration, mock billers and generated code are excluded.

4.2 Technical Constraints
Area	Constraint from the brief
Language and framework	One of Java Spring Boot, .NET, Node NestJS or Python FastAPI, declared in Phase 1 and fixed afterwards. Team choice: Language: Python; Framework: FastAPI.
Database	Relational database with at least 10 tables; schema migrations stored in the repository.
API	At least 20 REST endpoints documented with OpenAPI, plus one asynchronous flow (a queue or in-application events first, then a broker in Phase 2).
Design patterns	At least 5 different patterns, each applied for a real reason.
Architecture	Layered or hexagonal modular monolith designed in Phase 1 and built first in Phase 2; Notifications and Reconciliation then evolve to an event-driven or service-based style, with an architecture decision record.
Docker	A Dockerfile for each runnable component and one docker compose file that starts the application, the database and the mock billers.
CI/CD	A GitHub Actions workflow that builds, lints, tests, reports coverage, builds images and deploys the stack locally.
Tests	Unit tests, integration tests for the API and database, and one automated test for each hard case (Appendix A).
5. Prioritization

The priorities of FR-1 to FR-28 are those given in the brief and have not been changed. The brief does not allow Must items to be removed; further requirements may be added. The brief gives no priorities for non-functional requirements, so the team assigned them: NFR-1 and NFR-3 to NFR-6 protect Must functional requirements and are Must; NFR-2 is Should because missing the throughput target does not make a payment incorrect.

Priority	Functional requirements	Count
Must	FR-1, FR-3, FR-4, FR-5, FR-6, FR-7, FR-8, FR-9, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-16, FR-18, FR-20, FR-22, FR-25	19
Should	FR-2, FR-17, FR-19, FR-21, FR-23, FR-24, FR-26	7
Could	FR-27, FR-28	2
Priority	Non-functional requirements	Count
Must	NFR-1, NFR-3, NFR-4, NFR-5, NFR-6	5
Should	NFR-2	1
6. Business Rules
6.1 Payment Flow

A payment passes through the following steps. Each step can fail, and the failure handling is defined in the table and in Section 6.2.

Step	Action	Rule and failure handling
1. Login and limits	The system identifies the customer and checks the verification level.	Basic accounts may pay at most 5,000 EGP per day (BR-01).
2. Bill inquiry	The biller is asked what the customer owes (for example 350.00 EGP).	An inquiry error is returned to the customer; nothing is held.
3. Fee and total	The service fee is added (for example 2.50 EGP) to give the total (352.50 EGP).	BR-03 to BR-06.
4. Fraud checks	Daily limit, number of payments in the last minute and blocked status are checked.	BR-01, BR-08. A failed check makes the payment Rejected.
5. Hold	The total moves from the available balance to the held balance. It is not spent yet.	Insufficient funds make the payment Rejected.
6. Call the biller	The payment is sent to the biller with a unique reference.	No answer within 10 seconds makes the payment Unknown (BR-09).
7. Confirmation	The hold becomes a final charge, PayLink credits its fee income and records the agent commission if an agent was involved.	BR-07. A refusal makes the payment Failed and the hold is released.
8. Receipt	The customer receives an SMS and a push notification.	Notification failure never changes the payment outcome; retries follow BR-11.
9. Night reconciliation	The biller's settlement file is compared with PayLink's records.	Differences are reported for support review.
6.2 Payment Life Cycle

Every payment is in exactly one state, and only the transitions below are allowed.

From	Event	To
Initiated	Fraud checks pass and wallet has enough funds	FundsHeld
Initiated	Fraud check fails or funds are insufficient	Rejected
FundsHeld	Request sent to biller	SentToBiller
SentToBiller	Biller confirms	Completed
SentToBiller	Biller refuses	Failed
SentToBiller	No answer within the timeout	Unknown
Unknown	Biller later confirms (callback, retry or settlement file)	Completed
Unknown	Biller later refuses, or reconciliation finds no payment	Failed
Failed	Hold released to the wallet	Refunded

Completed, Rejected and Refunded are final. A payment in Unknown is never refunded automatically: money is returned only once the system is sure that the biller did not receive it.

6.3 Biller Characteristics
Biller	Service	Protocol and format	Behaviour to handle
ElectroCo	Electricity bills	REST, JSON	Fast (under 1 second). Inquiry by meter number. Payment confirmed immediately.
AquaCo	Water bills	SOAP-style XML over HTTP	Slower (2 to 4 seconds). Different field names and error codes. Rejects payments above the bill amount.
TopUpNet	Mobile top-up	REST, JSON, asynchronous	Replies "accepted" first, then calls PayLink's callback URL minutes later with "success" or "failed".
NetCo (optional)	Internet bills	Daily batch CSV file	No live inquiry. PayLink uploads a file of payments once per day and receives a result file the next morning.

In Phase 2, ElectroCo announces a new API version (changed field names, amounts in piasters instead of pounds, signed requests). It must be absorbed by changing only the ElectroCo integration (NFR-4).

6.4 Configurable Rules

All values are held in configuration, not in code, and are editable by an administrator (FR-24).

ID	Rule	Value
BR-01	Daily payment limit	5,000 EGP for Basic accounts; 30,000 EGP for Verified accounts
BR-02	Single payment limits	Minimum 5 EGP; maximum 10,000 EGP
BR-03	Fee for electricity and water	Fixed 2.50 EGP
BR-04	Fee for mobile top-up	1.5% of the amount, minimum 1 EGP
BR-05	Fee for internet	Tiered: 2 EGP up to 200 EGP; 4 EGP above
BR-06	Promotion	During a promotion period the fee is 0 for one chosen biller (configurable start and end dates)
BR-07	Agent commission	40% of the service fee, credited to the agent's wallet when the payment completes
BR-08	Velocity rule	More than 5 payments in 60 seconds from one account blocks it for 10 minutes
BR-09	Biller timeout	10 seconds for live billers; after that the payment becomes Unknown
BR-10	Retries for Unknown payments	Re-queried up to 3 times (after 1, 5 and 15 minutes) before waiting for reconciliation
BR-11	Notification retry	An SMS or email that fails is retried 3 times, then marked undelivered
6.5 Money Integrity Rules
ID	Rule
BR-12	Ledger. Every money movement is a ledger entry. A balance is the sum of its ledger entries and is never overwritten directly.
BR-13	Hold before call. Funds are held before the biller is called and are not spent until the biller confirms.
BR-14	Idempotency. A unique value sent with a request ensures that sending it twice has the effect of sending it once.
BR-15	Exact decimals. All money uses exact decimal types, never floating point.
7. Ambiguities, Open Questions and Decisions

Every requirement in Sections 3 to 6 that is not tagged is stated in the brief. The table groups the points on which the brief is unclear or silent into ten topics and gives the working decision taken by the team for each. Assumptions are decisions the team made within the scope of the brief. Open questions need instructor confirmation, and the answer may change the related assumption; they are marked as provisional and will be raised in the lab or on the course page. Entries AMB-01, AMB-04, AMB-05 and AMB-06 contain open questions; all other entries are assumptions only. The clarifications for the performance and coverage targets are given as notes under the non-functional requirements (Section 4.1).

ID	Topic and the unclear point	Assumptions and decisions	Open questions for the instructor
AMB-01	Registration and Verification. The flow identifies the customer, but no requirement defines registration data, login or roles; FR-2 does not say who upgrades a customer or on what evidence.	Registration collects the minimum identity data needed to create a customer and wallet (final fields are fixed in the ER diagram). A simple credential-based login with four roles (customer, agent, support employee, administrator) is assumed so that role-specific requirements can be tested.
Provisional: an administrator performs the upgrade to Verified; no real identity check is built.	Who upgrades a customer to Verified, and on what evidence? Is an administrator upgrade without an identity check acceptable?
AMB-02	Payment Limits. The brief does not say whether the minimum and maximum apply to the bill amount or the total, how per-service limits (FR-6) interact with them, whether a breach creates a Rejected payment, or what the basis and day boundary of the daily limit are.	Limits apply to the bill amount excluding fee. Per-service limits apply in addition to BR-02 and the stricter one wins. A breach creates a Rejected payment with a reason.
The daily amount counts payments in FundsHeld, SentToBiller, Unknown or Completed; Rejected, Failed and Refunded payments are excluded. A day is the calendar day in Cairo time (Africa/Cairo), also used for FR-28.	None.
AMB-03	Fraud and Account Blocking. It is not stated whether the sixth payment is accepted, how the 60 seconds are measured, what a block affects, or whether support can lift an automatic block.	A sliding 60-second window counts payment attempts per account, excluding idempotent replays. The sixth attempt is Rejected and the account is blocked for 10 minutes.
A block (manual or velocity) prevents new payments only; balance and history stay viewable. An unblock by support lifts any block.	None.
AMB-04	Agent Accounts and Top-ups. It is not stated how agent accounts are created, whose wallet funds an agent-initiated payment, or what limits, fees and wallet effects apply to top-ups.	Top-ups are simulated, carry no fee, accept any positive amount and have no limit. The ledger records the channel (card or agent). An agent-cash top-up does not debit the agent's wallet in Phase 1.
Provisional: agents are created by an administrator and have a wallet. An agent-initiated payment is debited from the customer's wallet under the customer's limits and checks; cash given to the agent enters the system as an agent-cash top-up (FR-4). The commission is credited to the agent's wallet.	How are agent accounts created, and whose wallet funds an agent-initiated payment?
AMB-05	Refund Handling. FR-27 refunds a Completed payment, but Section 2.5 of the brief allows Refunded only after Failed and makes Completed final.	The life cycle of Section 6.2 is not changed. If FR-27 (Could) is built, a refund is a separate refund request with compensating ledger entries, and the payment stays Completed.	How are the fee and the agent commission treated when a Completed payment is refunded? Treatment is deferred until the instructor clarifies.
AMB-06	Biller Responses and Callbacks. BR-10 requires re-querying the biller, but the brief describes no status-lookup call. The 10-second timeout is defined for live billers only; the wait for TopUpNet's callback and the handling of NetCo (no inquiry, daily batch) are not defined.	Provisional: each live mock biller offers a payment lookup by PayLink's unique reference.
Provisional: TopUpNet's "accepted" reply must arrive within 10 seconds; the payment then stays SentToBiller and becomes Unknown if no callback arrives within a configurable wait (value fixed in the design). For optional NetCo, payments stay SentToBiller until the result file arrives and the customer supplies the amount.	Does the instructors' contract include a payment lookup by reference? What wait applies to the TopUpNet callback, and how is NetCo handled? To be confirmed when the contract is released.
AMB-07	Fees and Promotions. The boundary of the internet fee tier, the rounding of percentage fees, the number of concurrent promotions and the time at which the promotion period is evaluated are not stated.	An amount of exactly 200.00 EGP costs 2.00 EGP and 200.01 EGP costs 4.00 EGP. Fees are rounded half-up to two decimals using exact decimals (BR-15).
At most one promotion is active at a time, evaluated at payment initiation. The agent commission on a zero fee is zero (BR-07).	None.
AMB-08	Notifications. Email appears in the Notifications module and BR-11 but not in FR-22; the retry interval and the meaning of "3 times" are not given; HC-2 requires telling the customer that the payment is being processed.	Email is supported as a channel without a mandatory trigger. Retries apply to every channel and mean 3 retries after the first failed attempt, at a configurable interval. The "being processed" message is returned in the response to the payment request; the final outcome is then notified under FR-22.	None.
AMB-09	Idempotency and Configuration. The scope and retention of the idempotency key, the values editable under FR-24 and the effect of a change on payments in progress are not stated.	A key is unique per customer account and is kept for the life of the payment record. The same key with a different payload is rejected as a conflict.
All values in BR-01 to BR-11 are editable. A change applies to payments initiated after it; payments in progress are unaffected.	None.
AMB-10	Audit and Reconciliation. The scope of "money movement" and "admin action", the settlement file format and schedule, the meaning of "difference", and the meaning of "reference" and "transaction history" are not defined.	A money movement is every ledger entry. An admin action is a catalogue change, configuration change, verification upgrade, block or unblock, or refund approval. For system-triggered movements the actor is "system" and the reason is the triggering event.
File formats come from the instructors' biller contract and reconciliation runs nightly. A difference is a payment missing on one side, or a status or amount mismatch. Reconciliation changes a payment only for the Unknown cases in Section 6.2.
The reference is the unique payment reference generated by PayLink and sent to the biller. The history lists the wallet's ledger entries.	None.
Appendix A – Hard-Case Traceability

Each hard case of the brief must become at least one automated test.

HC	Situation	Covered by
HC-1	The mobile app sends the same payment twice because the network was slow.	FR-10, NFR-1
HC-2	ElectroCo takes 12 seconds to answer.	FR-13
HC-3	AquaCo refuses with an error code.	FR-12, FR-22
HC-4	Two payments from the same wallet arrive at the same moment and the balance covers only one.	FR-12, NFR-1
HC-5	The SMS provider is down when a payment completes.	FR-23
HC-6	TopUpNet calls the callback twice with "success".	FR-14, NFR-1
HC-7	The nightly settlement file lists a payment PayLink has as Failed.	FR-26
HC-8	A new biller must be added.	FR-15, NFR-4
