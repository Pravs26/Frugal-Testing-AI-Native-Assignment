
import asyncio
from playwright.async_api import async_playwright

HTTP_URL = "http://127.0.0.1:8000"
WS_URL = "ws://127.0.0.1:8765"

MAX_DELAY_MS = 8000
REQUIRED_MESSAGES = 7


def fibonacci_delay(index):
    """Return Fibonacci-based delay in milliseconds, capped at 8000."""
    a, b = 1, 1

    for _ in range(index):
        a, b = b, a + b

    return min(1000 * a, MAX_DELAY_MS)


async def main():
    delivered_count = 0
    received_count = 0
    delivery_complete = asyncio.Event()

    expected_delays = [
        1000, 1000, 2000, 3000, 5000, 8000, 8000
    ]

    async with async_playwright() as p:
        print("Launching Chromium...")

        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        async def websocket_handler(route):
            nonlocal delivered_count, received_count

            print("Intercepting WebSocket messages...")

            # Connect to the real WebSocket server.
            server = route.connect_to_server()

            # Queue server messages to preserve their order.
            message_queue = asyncio.Queue()

            async def delivery_worker():
                nonlocal delivered_count

                while True:
                    message = await message_queue.get()

                    try:
                        message_number = delivered_count + 1
                        delay_ms = fibonacci_delay(
                            message_number - 1
                        )

                        print(
                            f"Message {message_number}: "
                            f"Fibonacci delay = {delay_ms} ms"
                        )

                        await asyncio.sleep(delay_ms / 1000)

                        # Deliver the delayed message to the browser.
                        route.send(message)

                        delivered_count += 1

                        print(
                            f"Message {message_number} "
                            f"delivered to browser."
                        )

                        if delivered_count >= REQUIRED_MESSAGES:
                            delivery_complete.set()

                    finally:
                        message_queue.task_done()

            # Start one worker for sequential message delivery.
            asyncio.create_task(delivery_worker())

            # Forward browser-to-server messages unchanged.
            route.on_message(
                lambda message: server.send(message)
            )

            # Capture server-to-browser messages.
            def queue_server_message(message):
                nonlocal received_count

                received_count += 1

                print(
                    f"SERVER RESPONSE {received_count} "
                    f"RECEIVED BY PROXY"
                )

                message_queue.put_nowait(message)

                print("Message added to delay queue.")

            server.on_message(queue_server_message)

        await page.route_web_socket(
            WS_URL,
            websocket_handler
        )

        print("Opening Canvas testbed...")
        await page.goto(HTTP_URL)

        print("Waiting for initial connection and active state...")

        await page.wait_for_function(
            """() => window.getCanvasTestState &&
                    window.getCanvasTestState().currentState === "active" """,
            timeout=15000
        )

        print(
            "Canvas is active. "
            "Sending five additional interactions..."
        )

        await page.evaluate(
            """() => {
                for (let i = 0; i < 5; i++) {
                    sendInteraction("click", {
                        x: 300,
                        y: 160
                    });
                }
            }"""
        )

        print("Waiting for all seven delayed messages...")

        try:
            await asyncio.wait_for(
                delivery_complete.wait(),
                timeout=60000
            )

        except asyncio.TimeoutError:
            raise AssertionError(
                f"Only {delivered_count} messages delivered "
                f"out of {REQUIRED_MESSAGES} expected. "
                f"Proxy received {received_count} messages."
            )

        print("\n--- FIBONACCI NETWORK DELAY RESULTS ---")

        print("Messages received by proxy:", received_count)
        print("Messages delivered:", delivered_count)
        print("Expected delay sequence:", expected_delays)
        print("Maximum configured delay:", MAX_DELAY_MS, "ms")

        assert received_count == REQUIRED_MESSAGES, (
            f"Expected {REQUIRED_MESSAGES} incoming messages, "
            f"but received {received_count}."
        )

        assert delivered_count == REQUIRED_MESSAGES

        actual_delays = [
            fibonacci_delay(index)
            for index in range(REQUIRED_MESSAGES)
        ]

        assert actual_delays == expected_delays

        assert max(actual_delays) == MAX_DELAY_MS
        assert actual_delays[-1] == MAX_DELAY_MS

        print("\nPASS: Seven messages received by proxy.")
        print("PASS: Seven messages delivered sequentially.")
        print("PASS: Fibonacci delay sequence verified.")
        print("PASS: Maximum delay capped at 8000 ms.")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
