
from test_circuit_breaker import CircuitBreaker, MAX_RETRIES


def test_circuit_opens_after_three_consecutive_failures():

    print("\n--- CIRCUIT BREAKER OPEN-STATE TEST ---")

    breaker = CircuitBreaker(MAX_RETRIES)

    print("Initial circuit state:", breaker.state)

    assert breaker.state == "CLOSED"
    assert breaker.can_attempt()

    # Simulate three consecutive interaction failures.
    for attempt in range(1, MAX_RETRIES + 1):

        print(f"\nSimulating failure {attempt}...")

        breaker.record_failure()

        print("Current state:", breaker.state)
        print("Failure count:", breaker.failures)

    # The circuit must now be OPEN.
    assert breaker.state == "OPEN"
    assert breaker.failures == MAX_RETRIES

    print("\nPASS: Circuit opened after three failures.")

    # Verify that another interaction is blocked.
    assert not breaker.can_attempt()

    print("PASS: Further interactions are blocked.")

    print("\nFINAL RESULT: PASS")


if __name__ == "__main__":
    test_circuit_opens_after_three_consecutive_failures()

