import hashlib
import hmac
import secrets
import time
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

app = FastAPI(title="Frugal Testing Q2 Replay Protection API")

# Demonstration secret shared by this local client and mock server.
# Do not use a hard-coded secret like this in a real production system.
SHARED_SECRET = b"frugal-testing-local-demo-secret"

transactions = {}
processed_requests = set()
security_alerts = []


def create_mac_message(
    raw_body: bytes,
    server_timestamp: str,
    client_timestamp: str,
    salt_sequence: str,
    challenge_token: str,
) -> bytes:
    """Build the exact byte sequence used by both client and server."""
    parts = [
        raw_body,
        server_timestamp.encode("utf-8"),
        client_timestamp.encode("utf-8"),
        salt_sequence.encode("utf-8"),
        challenge_token.encode("utf-8"),
    ]
    return b"|".join(parts)


@app.get("/")
def home():
    return {"message": "Frugal Testing Q2 replay-protection API is running"}


@app.post("/transactions", status_code=201)
async def create_transaction(request: Request):
    """Create a transaction and issue its challenge details."""
    try:
        initial_body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    transaction_id = secrets.token_hex(8)
    challenge_token = secrets.token_urlsafe(24)
    salt_sequence = secrets.token_hex(8)

    server_timestamp = str(time.time_ns() // 1_000)

    transactions[transaction_id] = {
        "challenge_token": challenge_token,
        "salt_sequence": salt_sequence,
        "server_timestamp": server_timestamp,
        "initial_data": initial_body,
    }

    response = JSONResponse(
        status_code=201,
        content={
            "message": "Transaction created",
            "transaction_id": transaction_id,
        },
    )
    response.headers["X-Transaction-ID"] = transaction_id
    response.headers["X-Frugal-Challenge"] = challenge_token
    response.headers["X-Server-Timestamp"] = server_timestamp
    response.headers["X-Salt-Sequence"] = salt_sequence

    return response


@app.put("/transactions/{transaction_id}")
async def update_transaction(transaction_id: str, request: Request):
    """Validate the HMAC and reject a repeated request."""
    transaction = transactions.get(transaction_id)

    if transaction is None:
        raise HTTPException(status_code=404, detail="Transaction not found")

    raw_body = await request.body()

    try:
        import json
        update_data = json.loads(raw_body)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    client_timestamp = request.headers.get("X-Frugal-Timestamp")
    challenge_token = request.headers.get("X-Frugal-Challenge")
    salt_sequence = request.headers.get("X-Frugal-Salt")
    received_mac = request.headers.get("X-Frugal-Mac")

    if not all([client_timestamp, challenge_token, salt_sequence, received_mac]):
        raise HTTPException(status_code=400, detail="Missing security headers")

    if challenge_token != transaction["challenge_token"]:
        raise HTTPException(status_code=401, detail="Invalid challenge token")

    if salt_sequence != transaction["salt_sequence"]:
        raise HTTPException(status_code=401, detail="Invalid salt sequence")

    try:
        client_time_value = int(client_timestamp)
        server_time_value = int(transaction["server_timestamp"])
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid timestamp")

    # Require the client timestamp to be close to the server-issued timestamp.
    if abs(client_time_value - server_time_value) > 30_000_000:
        raise HTTPException(status_code=401, detail="Timestamp outside allowed window")

    message = create_mac_message(
        raw_body,
        transaction["server_timestamp"],
        client_timestamp,
        salt_sequence,
        challenge_token,
    )

    expected_mac = hmac.new(
        SHARED_SECRET,
        message,
        hashlib.sha512,
    ).hexdigest()

    if not hmac.compare_digest(received_mac, expected_mac):
        raise HTTPException(status_code=401, detail="HMAC validation failed")

    # The same transaction, timestamp and MAC must not be accepted twice.
    replay_key = (transaction_id, client_timestamp, received_mac)

    if replay_key in processed_requests:
        alert = {
            "event": "REPLAY_ATTACK_DETECTED",
            "transaction_id": transaction_id,
            "timestamp": client_timestamp,
            "detected_at": datetime.now(timezone.utc).isoformat(),
            "risk": "HIGH",
        }
        security_alerts.append(alert)

        print(f"[HIGH-RISK SECURITY ALERT] Replay detected: {alert}")

        raise HTTPException(
            status_code=409,
            detail="Replay attack detected. Duplicate request rejected.",
        )

    processed_requests.add(replay_key)
    transaction["latest_update"] = update_data

    return {
        "message": "Transaction updated successfully",
        "transaction_id": transaction_id,
        "status": "accepted",
    }


@app.get("/security-alerts")
def get_security_alerts():
    """Return replay alerts recorded by the mock server."""
    return {"alerts": security_alerts}