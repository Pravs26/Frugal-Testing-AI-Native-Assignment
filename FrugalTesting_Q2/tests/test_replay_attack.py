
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
    """Create the exact message used for HMAC-SHA512."""
    parts = [
        raw_body,
        server_timestamp.encode("utf-8"),
        client_timestamp.encode("utf-8"),
        salt_sequence.encode("utf-8"),
        challenge_token.encode("utf-8"),
    ]

    return b"|".join(parts)


def test_identical_request_is_rejected_as_replay():
    session = requests.Session()

    try:
        # STEP 1: Create the initial transaction using POST.
        initial_response = session.post(
            f"{BASE_URL}/transactions",
            json={
                "account": "TEST-001",
                "amount": 500,
            },
            timeout=5,
        )

        assert initial_response.status_code == 201, (
            f"Transaction creation failed: "
            f"{initial_response.status_code} {initial_response.text}"
        )

        # Extract server-generated values from response headers.
        transaction_id = initial_response.headers["X-Transaction-ID"]
        challenge_token = initial_response.headers["X-Frugal-Challenge"]
        server_timestamp = initial_response.headers["X-Server-Timestamp"]
        salt_sequence = initial_response.headers["X-Salt-Sequence"]

        print(f"\nTransaction ID: {transaction_id}")
        print(f"Challenge token received: {bool(challenge_token)}")
        print(f"Server timestamp: {server_timestamp}")
        print(f"Salt sequence received: {bool(salt_sequence)}")

        # STEP 2: Prepare the exact raw PUT request body.
        raw_body = json.dumps(
            {
                "account": "TEST-001",
                "amount": 750,
                "operation": "UPDATE",
            },
            separators=(",", ":"),
        ).encode("utf-8")

        # Generate a localized microsecond timestamp.
        client_timestamp = str(time.time_ns() // 1_000)

        # Construct the HMAC message.
        message = create_mac_message(
            raw_body,
            server_timestamp,
            client_timestamp,
            salt_sequence,
            challenge_token,
        )

        # Generate the HMAC-SHA512 signature.
        mac = hmac.new(
            SHARED_SECRET,
            message,
            hashlib.sha512,
        ).hexdigest()

        # Preserve the exact same headers for both PUT requests.
        headers = {
            "Content-Type": "application/json",
            "X-Frugal-Timestamp": client_timestamp,
            "X-Frugal-Challenge": challenge_token,
            "X-Frugal-Salt": salt_sequence,
            "X-Frugal-Mac": mac,
        }

        update_url = f"{BASE_URL}/transactions/{transaction_id}"

        # STEP 3: Send the original PUT request.
        first_response = session.put(
            update_url,
            data=raw_body,
            headers=headers,
            timeout=5,
        )

        # Record when the first PUT has completed.
        first_put_completed_at = time.perf_counter()

        assert first_response.status_code == 200, (
            f"Original PUT failed: "
            f"{first_response.status_code} {first_response.text}"
        )

        print("\nOriginal PUT: ACCEPTED (HTTP 200)")

        # STEP 4: Immediately resend the identical request.
        replay_dispatch_started_at = time.perf_counter()

        replay_gap_ms = (
            replay_dispatch_started_at - first_put_completed_at
        ) * 1000

        replay_response = session.put(
            update_url,
            data=raw_body,
            headers=headers,
            timeout=5,
        )

        print(f"Replay response: HTTP {replay_response.status_code}")
        print(
            "Time between first PUT completion and replay dispatch: "
            f"{replay_gap_ms:.3f} ms"
        )

        # STEP 5: Detect an unsuccessful replay-protection implementation.
        if replay_response.status_code in (200, 201):
            raise AssertionError(
                "[HIGH-RISK VULNERABILITY] Duplicate request was accepted. "
                "The API allowed a replay attack."
            )

        # The expected result is HTTP 409 Conflict.
        assert replay_response.status_code == 409, (
            f"Expected HTTP 409 for replay, but received "
            f"{replay_response.status_code}: {replay_response.text}"
        )

        # Verify the replay dispatch gap is within 150 milliseconds.
        assert replay_gap_ms <= 150, (
            f"Replay dispatch gap was {replay_gap_ms:.3f} ms, "
            "exceeding the 150 ms requirement."
        )

        # STEP 6: Verify that the server recorded a security alert.
        alerts_response = session.get(
            f"{BASE_URL}/security-alerts",
            timeout=5,
        )

        assert alerts_response.status_code == 200

        alerts = alerts_response.json()["alerts"]

        assert any(
            alert["event"] == "REPLAY_ATTACK_DETECTED"
            and alert["transaction_id"] == transaction_id
            for alert in alerts
        ), "Replay security alert was not recorded."

        print("\n========== Q2 REPLAY TEST RESULTS ==========")
        print("PASS: Initial POST created a transaction.")
        print("PASS: Server challenge and timestamp extracted.")
        print("PASS: HMAC-SHA512 signature generated.")
        print("PASS: Original PUT accepted with HTTP 200.")
        print("PASS: Identical replay rejected with HTTP 409.")
        print("PASS: Replay dispatch gap was within 150 ms.")
        print("PASS: High-risk replay alert recorded.")
        print("============================================")

    finally:
        session.close()
