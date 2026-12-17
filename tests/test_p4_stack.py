"""Run with P4_LIVE=1 against the isolated Compose verification database."""

import os
import time
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import psycopg2
import pytest
import redis
from psycopg2.extras import register_uuid

from app.modules.fees.commission import credit_completed_payment
from app.modules.fees.policy_store import read_policy, replace_policy
from app.modules.fees.pricing import FeePolicy, Service, quote

pytestmark = pytest.mark.skipif(
    os.getenv("P4_LIVE") != "1", reason="requires isolated P4 Compose stack"
)


def ok(response):
    assert response.is_success, response.text
    return response.json()


def register(client, role):
    value = uuid4().int
    email = f"p4-{value}@example.test".replace(".test", ".com")
    password = "p4-demo-pass"
    user = ok(
        client.post(
            "/users",
            json={
                "national_id": str(value % 10**14).zfill(14),
                "full_name": "P4 test fixture",
                "email": email,
                "phone_number": "010" + str(value % 10**8).zfill(8),
                "password": password,
                "role": "Customer",
            },
        )
    )
    if role != "Customer":
        with closing(connect()) as conn, conn, conn.cursor() as cursor:
            cursor.execute(
                "UPDATE users SET role = %s WHERE user_id = %s", (role, user["user_id"])
            )
    token = ok(
        client.post("/users/login", json={"email": email, "password": password})
    )["access_token"]
    return user["user_id"], {"Authorization": f"Bearer {token}"}


def connect():
    connection = psycopg2.connect(os.environ["DATABASE_URL"])
    register_uuid(conn_or_curs=connection)
    return connection


@pytest.fixture
def funded_customer():
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=12) as client:
        ok(client.get("/health"))
        customer, headers = register(client, "Customer")
        _, admin = register(client, "Admin")
        billers = ok(client.get("/billers", headers=admin))
        biller = next((item for item in billers if item["name"] == "ElectroCo"), None)
        if biller is None:
            biller = ok(
                client.post(
                    "/billers",
                    headers=admin,
                    json={
                        "name": "ElectroCo",
                        "services": [
                            {
                                "name": "Electricity Bill",
                                "min_amount": "5.00",
                                "max_amount": "10000.00",
                                "input_fields": [
                                    {"field_name": "meter_number", "label": "Meter"}
                                ],
                            }
                        ],
                    },
                )
            )
        ok(
            client.post(
                f"/wallets/{customer}/topup",
                headers={**headers, "Idempotency-Key": str(uuid4())},
                json={"amount": "500.00", "method": "card"},
            )
        )
        yield client, headers, biller["services"][0]["service_id"]


def submit_payment(client, headers, service_id):
    return ok(
        client.post(
            "/payments",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "service_id": service_id,
                "amount": "350.00",
                "input_values": {"meter_number": "123456"},
            },
        )
    )


@pytest.fixture
def completed_payment(funded_customer):
    client, headers, service_id = funded_customer
    payment = submit_payment(client, headers, service_id)
    assert payment["status"] == "completed"
    return client, payment["payment_id"]


def rows_for(payment_id):
    with closing(connect()) as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT channel, state, attempts, last_error, message FROM notifications WHERE payment_id = %s",
            (payment_id,),
        )
        return {row[0]: row[1:] for row in cursor.fetchall()}


def wait_for(predicate):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.25)
    pytest.fail("Timed out waiting for notification worker")


def test_hc5_with_payment_http_api_postgres_redis_and_worker(completed_payment):
    _, payment_id = completed_payment

    def finished():
        rows = rows_for(payment_id)
        return (
            rows.get("sms", [None])[0] == "undelivered"
            and rows.get("push", [None])[0] == "delivered"
        )

    wait_for(finished)
    original = rows_for(payment_id)
    assert original["sms"][:3] == ("undelivered", 4, "Simulated sms outage")
    assert original["push"][:2] == ("delivered", 1)
    assert original["email"][:2] == ("delivered", 1)
    assert "352.50 EGP" in original["sms"][3]

    broker = redis.Redis(host="127.0.0.1", decode_responses=True)
    duplicate = broker.xadd(
        "payment-events", {"type": "PaymentCompleted", "payment_id": payment_id}
    )
    wait_for(
        lambda: any(
            group["name"] == "paylink-notifications"
            and group["last-delivered-id"] == duplicate
            and group["pending"] == 0
            for group in broker.xinfo_groups("payment-events")
        )
    )
    assert rows_for(payment_id) == original
    with closing(connect()) as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT status FROM payments WHERE payment_id = %s", (payment_id,)
        )
        assert cursor.fetchone() == ("completed",)
        cursor.execute(
            "SELECT entry_type, count(*) FROM ledger_entries WHERE payment_id = %s GROUP BY entry_type",
            (payment_id,),
        )
        assert dict(cursor.fetchall()) == {"hold": 2, "charge": 1, "fee": 1}


def test_live_commission_api_and_fee_settings(completed_payment):
    from app.modules.ledger.repository import LedgerRepository

    client, payment_id = completed_payment
    agent, _ = register(client, "Agent")
    admin, _ = register(client, "Admin")
    unrelated, _ = register(client, "Customer")
    ledger = LedgerRepository.get_instance()
    with closing(connect()) as conn, conn, conn.cursor() as cursor:
        initial = read_policy(conn)
        changed = FeePolicy.model_validate({**initial.model_dump(), "water": "3.10"})
        with pytest.raises(PermissionError):
            replace_policy(
                conn, actor_id=unrelated, policy=changed, reason="test unauthorized"
            )
        replace_policy(
            conn, actor_id=admin, policy=changed, reason="test runtime change"
        )
        new_quote = quote(
            read_policy(conn), Service.WATER, uuid4(), Decimal(350), datetime.now(UTC)
        )
        assert new_quote.total == Decimal("353.10")
        replace_policy(
            conn, actor_id=admin, policy=initial, reason="restore test defaults"
        )
        rate = initial.commission_rate
        assert credit_completed_payment(
            conn, ledger, payment_id=payment_id, verified_agent_id=agent, rate=rate
        ) == Decimal("1.00")
        assert (
            credit_completed_payment(
                conn, ledger, payment_id=payment_id, verified_agent_id=agent, rate=rate
            )
            == 0
        )
        cursor.execute(
            """
            SELECT l.amount, a.actor FROM ledger_entries l
            JOIN p4_audit a ON a.entity = l.entry_id::text
            JOIN wallets w ON w.wallet_id = l.wallet_id
            WHERE l.payment_id = %s AND l.entry_type = 'commission' AND w.user_id = %s
            """,
            (payment_id, agent),
        )
        assert cursor.fetchall() == [(Decimal("1.00"), "system")]

        for status, fee in [
            ("failed", "2.50"),
            ("unknown", "2.50"),
            ("rejected", "2.50"),
            ("completed", "0.00"),
        ]:
            identifier = uuid4()
            cursor.execute(
                """
                INSERT INTO payments (payment_id, payment_reference, customer_id, wallet_id, service_id,
                    customer_reference, input_values, amount, fee, status, idempotency_key, request_hash)
                SELECT %s, %s, customer_id, wallet_id, service_id, customer_reference, input_values,
                       amount, %s, %s, %s, request_hash FROM payments WHERE payment_id = %s
                """,
                (identifier, str(identifier), fee, status, str(identifier), payment_id),
            )
            assert (
                credit_completed_payment(
                    conn,
                    ledger,
                    payment_id=identifier,
                    verified_agent_id=agent,
                    rate=rate,
                )
                == 0
            )
        cursor.execute(
            "SELECT count(*) FROM agent_commissions WHERE payment_id = %s",
            (payment_id,),
        )
        assert cursor.fetchone() == (1,)


def test_fee_admin_router_with_existing_authorization(completed_payment):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.modules.fees.admin import router

    client, _ = completed_payment
    _, auth_admin = register(client, "Admin")
    _, auth_customer = register(client, "Customer")
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as admin_api:
        endpoint = "/admin/fee-policy"
        current = ok(admin_api.get(endpoint, headers=auth_admin))
        payload = {
            "policy": {**current, "electricity": "3.50"},
            "reason": "test settings",
        }
        assert (
            admin_api.put(endpoint, headers=auth_customer, json=payload).status_code
            == 403
        )
        assert admin_api.put(endpoint, json=payload).status_code == 401
        invalid = {"policy": {**current, "electricity": 3.50}, "reason": "reject float"}
        assert (
            admin_api.put(endpoint, headers=auth_admin, json=invalid).status_code == 422
        )
        try:
            ok(admin_api.put(endpoint, headers=auth_admin, json=payload))
            assert (
                ok(admin_api.get(endpoint, headers=auth_admin))["electricity"] == "3.50"
            )
        finally:
            ok(
                admin_api.put(
                    endpoint,
                    headers=auth_admin,
                    json={"policy": current, "reason": "restore test defaults"},
                )
            )


def test_retry_command_completion_reuses_notifications_and_commission(funded_customer):
    from app.modules.biller_integration.electroco import ElectroCoAdapter
    from app.modules.payments.repository import PaymentRepository
    from app.modules.payments.retries import CheckPaymentStatusCommand
    from app.modules.payments.service import PaymentService

    client, headers, service_id = funded_customer
    agent, agent_headers = register(client, "Agent")
    body = electricity_payment(service_id)
    approved = approve_checkout(client, headers, agent, body)
    mock_url = "http://127.0.0.1:8001"
    with httpx.Client(base_url=mock_url) as biller:
        ok(biller.post("/admin/mode", json={"mode": "slow", "delay_seconds": 15}))
        try:
            payment = ok(
                client.post(
                    "/payments", headers={**agent_headers, **approved}, json=body
                )
            )
        finally:
            ok(biller.post("/admin/mode", json={"mode": "normal"}))

    assert payment["status"] == "unknown"
    payment_id = UUID(payment["payment_id"])
    assert not rows_for(payment_id)
    service = PaymentService.get_instance()
    command = CheckPaymentStatusCommand(
        payment_id=payment_id,
        reference=payment["payment_reference"],
        adapter=ElectroCoAdapter(base_url=mock_url),
        repository=PaymentRepository.get_instance(),
        publish=service._publish,
    )
    with (
        closing(connect()) as connection,
        connection,
        redis.Redis(host="127.0.0.1", decode_responses=True) as broker,
    ):
        assert commissions_for(payment_id) == []
        assert command.execute()
        assert commissions_for(payment_id) == [(UUID(agent), Decimal("1.00"))]
        assert command.execute()
        assert commissions_for(payment_id) == [(UUID(agent), Decimal("1.00"))]
        events = [
            event_id
            for event_id, fields in broker.xrevrange("payment-events")
            if fields.get("payment_id") == str(payment_id)
            and fields["type"] == "PaymentCompleted"
        ]
        assert len(events) == 2
        wait_for(
            lambda: any(
                group["name"] == "paylink-notifications"
                and group["last-delivered-id"] == events[0]
                and group["pending"] == 0
                for group in broker.xinfo_groups("payment-events")
            )
        )

        wait_for(lambda: rows_for(payment_id).get("push", (None,))[0] == "delivered")
        assert set(rows_for(payment_id)) == {"sms", "push", "email"}
        assert "352.50 EGP" in rows_for(payment_id)["push"][-1]
        assert (
            ok(client.get(f"/payments/{payment_id}", headers=headers))["status"]
            == "completed"
        )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT entry_type, count(*) FROM ledger_entries WHERE payment_id = %s GROUP BY entry_type",
                (payment_id,),
            )
            assert dict(cursor.fetchall()) == {
                "hold": 2,
                "charge": 1,
                "fee": 1,
                "commission": 1,
            }
            cursor.execute(
                "SELECT agent_id, amount FROM agent_commissions WHERE payment_id = %s",
                (payment_id,),
            )
            assert cursor.fetchall() == [(UUID(agent), Decimal("1.00"))]


def test_customer_approval_is_scoped_before_any_debit(funded_customer):
    from app.modules.payments.agent_authorization import customer_for, matching_approval
    from app.modules.payments.dtos import CreatePaymentDTO

    client, customer, service_id = funded_customer
    agent_id, _ = register(client, "Agent")
    other_agent_id, other_agent = register(client, "Agent")
    body = {
        "service_id": service_id,
        "amount": "350.00",
        "input_values": {"meter_number": "123456"},
    }
    assert (
        client.post(
            "/payment-authorizations",
            headers=other_agent,
            json={**body, "agent_id": agent_id},
        ).status_code
        == 403
    )
    approval = ok(
        client.post(
            "/payment-authorizations",
            headers=customer,
            json={**body, "agent_id": agent_id},
        )
    )
    grant, key = approval["authorization"], approval["idempotency_key"]
    dto = CreatePaymentDTO.model_validate(body)
    assert customer_for(grant, key, UUID(agent_id), dto) is not None
    with closing(connect()) as connection, connection, connection.cursor() as cursor:
        matched = matching_approval(connection, UUID(grant), UUID(agent_id), dto)
        assert matched and matched[1] == Decimal("352.50")
        assert (
            matching_approval(connection, UUID(grant), UUID(other_agent_id), dto)
            is None
        )
        assert (
            matching_approval(
                connection,
                UUID(grant),
                UUID(agent_id),
                dto.model_copy(update={"amount": Decimal(351)}),
            )
            is None
        )
        assert customer_for(grant, str(uuid4()), UUID(agent_id), dto) is None
        cursor.execute(
            "UPDATE p4_payment_authorizations SET expires_at = now() - interval '1 second' WHERE authorization_id = %s",
            (grant,),
        )
        assert matching_approval(connection, UUID(grant), UUID(agent_id), dto) is None


def electricity_payment(service_id):
    return {
        "service_id": service_id,
        "amount": "350.00",
        "input_values": {"meter_number": "123456"},
    }


def approve_checkout(client, customer_headers, agent_id, body):
    approval = ok(
        client.post(
            "/payment-authorizations",
            headers=customer_headers,
            json={**body, "agent_id": agent_id},
        )
    )
    return {
        "Idempotency-Key": approval["idempotency_key"],
        "Payment-Authorization": approval["authorization"],
    }


def commissions_for(payment_id):
    with closing(connect()) as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT agent_id, amount FROM agent_commissions WHERE payment_id = %s",
            (payment_id,),
        )
        return cursor.fetchall()


def ensure_service(client, admin, biller_name, service_name, field_name):
    payload = {
        "name": service_name,
        "min_amount": "5.00",
        "max_amount": "10000.00",
        "input_fields": [{"field_name": field_name, "label": "Account"}],
    }
    for biller in ok(client.get("/billers", headers=admin)):
        if biller["name"] == biller_name:
            for service in biller["services"]:
                if service["name"] == service_name:
                    return service["service_id"]
            return ok(
                client.post(
                    f"/billers/{biller['biller_id']}/services",
                    headers=admin,
                    json=payload,
                )
            )["service_id"]
    return ok(
        client.post(
            "/billers", headers=admin, json={"name": biller_name, "services": [payload]}
        )
    )["services"][0]["service_id"]


def test_main_api_applies_runtime_fee_strategies_and_promotion(funded_customer):
    client, customer, electricity = funded_customer
    _, admin = register(client, "Admin")
    water = ensure_service(client, admin, "AquaCo", "Water Bill", "account_number")
    top_up = ensure_service(client, admin, "TopUpNet", "Mobile Top-up", "phone_number")
    internet = ensure_service(client, admin, "ElectroCo", "Internet", "meter_number")
    endpoint = "/admin/fee-policy"
    policy = ok(client.get(endpoint, headers=admin))
    assert (
        client.put(
            endpoint, headers=customer, json={"policy": policy, "reason": "test"}
        ).status_code
        == 403
    )

    for service_id, fields, amount, fee in (
        (electricity, {"meter_number": "123456"}, None, "2.50"),
        (water, {"account_number": "ACC-1001"}, None, "2.50"),
        (top_up, {"phone_number": "01000000000"}, "100.00", "1.50"),
        (top_up, {"phone_number": "01000000000"}, "10.00", "1.00"),
        (internet, {"meter_number": "123456"}, "200.00", "2.00"),
        (internet, {"meter_number": "123456"}, "200.01", "4.00"),
    ):
        result = ok(
            client.post(
                "/payment-inquiries",
                headers=customer,
                json={
                    "service_id": service_id,
                    "input_values": fields,
                    "amount": amount,
                },
            )
        )
        assert Decimal(result["fee"]) == Decimal(fee)

    electricity_service = ok(
        client.get(f"/billers/services/{electricity}", headers=admin)
    )
    biller_id = electricity_service["biller_id"]
    try:
        changed = {**policy, "electricity": "3.75"}
        ok(
            client.put(
                endpoint,
                headers=admin,
                json={"policy": changed, "reason": "test runtime update"},
            )
        )
        initial_key = {"Idempotency-Key": str(uuid4())}
        body = {**electricity_payment(electricity), "amount": "70.00"}
        first = ok(
            client.post("/payments", headers={**customer, **initial_key}, json=body)
        )
        assert Decimal(first["fee"]) == Decimal("3.75")
        active = {
            **changed,
            "promotion": {
                "biller_id": biller_id,
                "starts_at": "2020-01-01T00:00:00Z",
                "ends_at": "2099-01-01T00:00:00Z",
            },
        }
        ok(
            client.put(
                endpoint,
                headers=admin,
                json={"policy": active, "reason": "test promotion"},
            )
        )
        quote_now = ok(
            client.post(
                "/payment-inquiries",
                headers=customer,
                json=electricity_payment(electricity),
            )
        )
        assert Decimal(quote_now["fee"]) == 0
        promoted = submit_payment(client, customer, electricity)
        assert Decimal(promoted["fee"]) == 0 and promoted["status"] == "completed"
        saved = ok(client.get(f"/payments/{first['payment_id']}", headers=customer))
        assert Decimal(saved["fee"]) == Decimal("3.75")
    finally:
        ok(
            client.put(
                endpoint,
                headers=admin,
                json={"policy": policy, "reason": "restore test policy"},
            )
        )


def test_api_agent_commission_success_failure_and_replay(funded_customer):
    client, customer, service_id = funded_customer
    _, admin = register(client, "Admin")
    identity = uuid4().int
    credentials = {
        "email": f"p4-agent-{identity}@example.com",
        "password": "p4-local-agent-pass",
    }
    profile = {
        **credentials,
        "national_id": str(identity % 10**14).zfill(14),
        "full_name": "P4 provisioned agent",
        "phone_number": "010" + str(identity % 10**8).zfill(8),
    }
    assert client.post("/users", json={**profile, "role": "Admin"}).status_code == 422
    assert (
        client.post("/users/agents", headers=customer, json=profile).status_code == 403
    )
    agent = ok(client.post("/users/agents", headers=admin, json=profile))
    token = ok(client.post("/users/login", json=credentials))["access_token"]
    agent_headers = {"Authorization": f"Bearer {token}"}
    body = {**electricity_payment(service_id), "amount": "100.00"}
    approved = approve_checkout(client, customer, agent["user_id"], body)
    assert (
        client.post(
            "/payments",
            headers={**agent_headers, **approved},
            json={**body, "amount": "101.00"},
        ).status_code
        == 403
    )
    paid = ok(
        client.post("/payments", headers={**agent_headers, **approved}, json=body)
    )
    assert paid["agent_id"] == agent["user_id"]
    assert paid["customer_id"] != agent["user_id"]
    assert paid["status"] == "completed"
    assert (
        ok(client.post("/payments", headers={**agent_headers, **approved}, json=body))[
            "payment_id"
        ]
        == paid["payment_id"]
    )
    assert commissions_for(paid["payment_id"]) == [
        (UUID(agent["user_id"]), Decimal("1.00"))
    ]
    wallet = ok(
        client.get(f"/wallets/{agent['user_id']}/balance", headers=agent_headers)
    )
    assert Decimal(wallet["available"]) == Decimal("1.00")

    with httpx.Client(base_url="http://127.0.0.1:8001") as biller:
        ok(biller.post("/admin/mode", json={"mode": "refuse"}))
        try:
            approved = approve_checkout(client, customer, agent["user_id"], body)
            refused = ok(
                client.post(
                    "/payments", headers={**agent_headers, **approved}, json=body
                )
            )
        finally:
            ok(biller.post("/admin/mode", json={"mode": "normal"}))
    assert refused["status"] == "refunded"
    assert commissions_for(refused["payment_id"]) == []
    wait_for(lambda: "push" in rows_for(refused["payment_id"]))
    assert "REFUSED" in rows_for(refused["payment_id"])["push"][-1]


def test_api_topup_callback_commission_is_confirmed_and_idempotent(funded_customer):
    client, customer, _ = funded_customer
    _, admin = register(client, "Admin")
    agent, agent_headers = register(client, "Agent")
    service_id = ensure_service(
        client, admin, "TopUpNet", "Mobile Top-up", "phone_number"
    )
    body = {
        "service_id": service_id,
        "amount": "100.00",
        "input_values": {"phone_number": "01000000000"},
    }
    approved = approve_checkout(client, customer, agent, body)
    with httpx.Client(base_url="http://127.0.0.1:8003") as biller:
        ok(
            biller.post(
                "/admin/mode", json={"outcome": "duplicate", "delay_seconds": 3}
            )
        )
        try:
            payment = ok(
                client.post(
                    "/payments", headers={**agent_headers, **approved}, json=body
                )
            )
            callback = {"reference": payment["payment_reference"], "status": "success"}
            assert (
                client.post("/billers/topupnet/callback", json=callback).status_code
                == 422
            )
            assert commissions_for(payment["payment_id"]) == []
            wait_for(lambda: commissions_for(payment["payment_id"]) != [])
            assert commissions_for(payment["payment_id"]) == [
                (UUID(agent), Decimal("0.60"))
            ]
            assert (
                ok(client.post("/billers/topupnet/callback", json=callback))["status"]
                == "duplicate"
            )
        finally:
            ok(biller.post("/admin/mode", json={"outcome": "success"}))


def test_approved_ceiling_blocks_fee_increase_and_free_promotion_earns_no_commission(
    funded_customer,
):
    client, customer, electricity = funded_customer
    _, admin = register(client, "Admin")
    agent, agent_headers = register(client, "Agent")
    body = electricity_payment(electricity)
    approved = approve_checkout(client, customer, agent, body)
    endpoint = "/admin/fee-policy"
    policy = ok(client.get(endpoint, headers=admin))
    biller_id = ok(client.get(f"/billers/services/{electricity}", headers=admin))[
        "biller_id"
    ]
    try:
        changed = {**policy, "electricity": "4.00"}
        ok(
            client.put(
                endpoint,
                headers=admin,
                json={"policy": changed, "reason": "test approval ceiling"},
            )
        )
        over_limit = client.post(
            "/payments", headers={**agent_headers, **approved}, json=body
        )
        assert over_limit.status_code == 422
        with closing(connect()) as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM payments WHERE idempotency_key = %s",
                (approved["Idempotency-Key"],),
            )
            assert cursor.fetchone() == (0,)
        promotion = {
            **changed,
            "promotion": {
                "biller_id": biller_id,
                "starts_at": "2020-01-01T00:00:00Z",
                "ends_at": "2099-01-01T00:00:00Z",
            },
        }
        ok(
            client.put(
                endpoint,
                headers=admin,
                json={"policy": promotion, "reason": "test zero commission"},
            )
        )
        paid = ok(
            client.post("/payments", headers={**agent_headers, **approved}, json=body)
        )
        assert paid["status"] == "completed"
        assert Decimal(paid["fee"]) == 0
        assert commissions_for(paid["payment_id"]) == []
    finally:
        ok(
            client.put(
                endpoint,
                headers=admin,
                json={"policy": policy, "reason": "restore test policy"},
            )
        )


def test_tiered_fees_are_charged_at_the_boundary(funded_customer):
    client, customer, _ = funded_customer
    _, admin = register(client, "Admin")
    internet = ensure_service(client, admin, "ElectroCo", "Internet", "meter_number")
    for amount, fee in (("200.00", "2.00"), ("200.01", "4.00")):
        paid = ok(
            client.post(
                "/payments",
                headers={**customer, "Idempotency-Key": str(uuid4())},
                json={**electricity_payment(internet), "amount": amount},
            )
        )
        assert paid["status"] == "completed"
        assert Decimal(paid["fee"]) == Decimal(fee)
