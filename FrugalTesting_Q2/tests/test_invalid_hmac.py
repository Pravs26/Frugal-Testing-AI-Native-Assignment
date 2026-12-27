
import hashlib
import hmac
import json
import time

import requests


BASE_URL = "http://127.0.0.1:8000"
SHARED_SECRET = b"frugal-testing-local-demo-secret"


def create_mac_message(
    raw_body,
    server_timestamp,
    client_timestamp,
    salt_sequence,
    challenge_token,
):
    parts = [
        raw_body,
        server_timestamp.encode("utf-8"),
        client_timestamp.encode("utf-8"),
        salt_sequence.encode("utf-8"),
        challenge_token.encode("utf-8"),
    ]
    return b"|".join(parts)


def test_invalid_hmac_is_rejected():
    session = requests.Session()

    try:
        # STEP 1: Create a transaction.
        post_response = session.post(
            f"{BASE_URL}/transactions",
            json={"account": "TEST-002", "amount": 500},
            timeout=5,
        )

        assert post_response.status_code == 201

        transaction_id = post_response.headers["X-Transaction-ID"]
        challenge_token = post_response.headers["X-Frugal-Challenge"]
        server_timestamp = post_response.headers["X-Server-Timestamp"]
        salt_sequence = post_response.headers["X-Salt-Sequence"]

        print(f"\nTransaction ID: {transaction_id}")

        # STEP 2: Prepare the raw PUT body.
        raw_body = json.dumps(
            {
                "account": "TEST-002",
                "amount": 900,
                "operation": "UPDATE",
            },
            separators=(",", ":"),
        ).encode("utf-8")

        client_timestamp = str(time.time_ns() // 1_000)

        message = create_mac_message(
            raw_body,
            server_timestamp,
            client_timestamp,
            salt_sequence,
            challenge_token,
        )

        # Generate the legitimate HMAC first.
        valid_mac = hmac.new(
            SHARED_SECRET,
            message,
            hashlib.sha512,
        ).hexdigest()

        # Deliberately corrupt the signature.
        invalid_mac = (
            ("0" if valid_mac[0] != "0" else "1")
            + valid_mac[1:]
        )

        headers = {
            "Content-Type": "application/json",
            "X-Frugal-Timestamp": client_timestamp,
            "X-Frugal-Challenge": challenge_token,
            "X-Frugal-Salt": salt_sequence,
            "X-Frugal-Mac": invalid_mac,
        }

        # STEP 3: Send the request with the invalid signature.
        response = session.put(
            f"{BASE_URL}/transactions/{transaction_id}",
            data=raw_body,
            headers=headers,
            timeout=5,
        )

        print(f"Invalid HMAC response: HTTP {response.status_code}")
        print(f"Response body: {response.text}")

        # STEP 4: Verify that the server rejects the request.
        assert response.status_code == 401, (
            f"Expected HTTP 401, received "
            f"{response.status_code}: {response.text}"
        )

        assert response.json()["detail"] == "HMAC validation failed"

        print("\nPASS: Invalid HMAC signature was rejected.")
        print("PASS: Server returned HTTP 401 Unauthorized.")
        print("PASS: Transaction update was not accepted.")

    finally:
        session.close()
