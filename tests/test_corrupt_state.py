import asyncio
import json
from playwright.async_api import async_playwright

HTTP_URL = "http://127.0.0.1:8000"
WS_URL = "ws://127.0.0.1:8765"


async def main():
    injected = {"value": False}
    original_balance = {"value": None}

    async with async_playwright() as p:
        print("Launching Chromium...")

        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        async def websocket_handler(route):
            print("Intercepting the real WebSocket connection...")

            # Connect to the actual WebSocket server.
            # This method is synchronous in Playwright.
            server = route.connect_to_server()

            # Forward messages from the browser to the real server.
            route.on_message(lambda message: server.send(message))

            # Intercept messages coming from the real server.
            def handle_server_message(message):
                if isinstance(message, bytes):
                    route.send(message)
                    return

                try:
                    data = json.loads(message)
                except (json.JSONDecodeError, TypeError):
                    route.send(message)
                    return

                # Forward the original server message first.
                route.send(message)

                # Inject corruption when the application is active.
                if (
                    data.get("type") == "state"
                    and data.get("state") == "active"
                    and not injected["value"]
                ):
                    original_balance["value"] = data.get("balance")

                    corrupted_message = {
                        "type": "corrupt",
                        "balance": "1e+7"
                    }

                    print("FAULT INJECTION: Sending corrupted balance.")
                    print("Original balance:", original_balance["value"])
                    print("Injected value:", corrupted_message["balance"])

                    route.send(json.dumps(corrupted_message))
                    injected["value"] = True

            server.on_message(handle_server_message)

        # Register interception before opening the page.
        await page.route_web_socket(WS_URL, websocket_handler)

        print("Opening Canvas testbed...")
        await page.goto(HTTP_URL)

        print("Waiting for frontend validation...")

        await page.wait_for_function(
            """() => window.lastStateError &&
                    window.lastStateError.name === "TypeError" &&
                    window.lastStateError.receivedValue === "1e+7" """,
            timeout=10000
        )

        result = await page.evaluate(
            """() => ({
                application: window.getCanvasTestState(),
                error: window.lastStateError,
                status: document.getElementById(
                    "connectionStatus"
                ).textContent
            })"""
        )

        print("\n--- CORRUPTED STATE TEST RESULTS ---")
        print("Injected value:", result["error"]["receivedValue"])
        print("Exception type:", result["error"]["name"])
        print("Error message:", result["error"]["message"])
        print("Frontend status:", result["status"])
        print("Original balance:", original_balance["value"])
        print("Application balance:", result["application"]["balance"])

        assert injected["value"], "WebSocket corruption was not injected."

        assert result["error"]["receivedValue"] == "1e+7"

        assert result["error"]["name"] == "TypeError"

        assert (
            result["application"]["balance"]
            == original_balance["value"]
        ), "FAIL: Corrupted data changed the original balance."

        print("\nPASS: Corrupted mathematical state was rejected.")
        print("PASS: Original balance remained unchanged.")

        await page.screenshot(
            path="evidence/Q1_corrupted_state_rejection.png",
            full_page=True
        )

        print(
            "Screenshot saved to "
            "evidence/Q1_corrupted_state_rejection.png"
        )

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
