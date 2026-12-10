import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = "http://127.0.0.1:8000"
stamp = str(int(time.time()))
email = f"concurrency.{stamp}@mail.com"
password = "secret123"


def call(method, path, body=None, token=None, key=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if key:
        req.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


status, user = call("POST", "/users", {
    "full_name": "Concurrency Test",
    "national_id": stamp.rjust(14, "1")[-14:],
    "email": email,
    "phone_number": "0100" + stamp[-7:],
    "password": password,
    "role": "Customer",
})
print("register:", status)
user_id = user["user_id"]

status, login = call("POST", "/users/login", {
    "email": email,
    "password": password,
})
print("login:", status)
token = login["access_token"]

status, topup = call(
    "POST",
    f"/wallets/{user_id}/topup",
    {"amount": "300.00", "method": "card"},
    token=token,
    key=f"concurrency-topup-{stamp}",
)
print("topup 300:", status)

status, billers = call("GET", "/billers", token=token)
service_id = None
for biller in billers:
    for service in biller.get("services", []):
        if service["name"] == "Electricity Bill" and service["is_active"]:
            service_id = service["service_id"]
print("billers:", status, "service found:", bool(service_id))


def pay(number):
    return call(
        "POST",
        "/payments",
        {
            "service_id": service_id,
            "amount": "200.00",
            "input_values": {"meter_number": "1234567890"},
        },
        token=token,
        key=f"concurrency-payment-{stamp}-{number}",
    )


with ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(pay, [1, 2]))

for number, (status, body) in enumerate(results, 1):
    print(f"payment {number}:", status, body.get("status") or body.get("message"))

status, balance = call(
    "GET", f"/wallets/{user_id}/balance", token=token
)
print("balance:", status, balance)
print("expected: one completed, one rejected for insufficient balance, available 97.50, held 0")
