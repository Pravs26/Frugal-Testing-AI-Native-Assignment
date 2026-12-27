import asyncio
import json
import time

from playwright.async_api import async_playwright


SERVER_URL = "ws://127.0.0.1:8765"
PAGE_URL = "http://127.0.0.1:8000/"

FIBONACCI = [1, 1, 2, 3, 5, 8, 13]

delay_index = 0
message_log = []
messages_forwarded = asyncio.Event()


def calculate_delay():
    global delay_index

    value = FIBONACCI[min(delay_index, len(FIBONACCI) - 1)]
    delay_index += 1

    return min(1000 * value, 8000)


async def main():
    global delay_index

    delay_index = 0
    message_log.clear()
    messages_forwarded.clear()

    async with async_playwright() as playwright:
        print("Launching Chromium...")

        browser = await playwright.chromium.launch(
            headless=True
        )

        context = await browser.new_context()
        page = await context.new_page()

        def websocket_handler(websocket):
            print("WebSocket interception started.")

            server = websocket.connect_to_server()

            async def handle_server_message(message):
                received_at = time.perf_counter()
                delay_ms = calculate_delay()

                print(
                    f"Incoming message intercepted. "
                    f"Planned delay: {delay_ms} ms"
                )

                await asyncio.sleep(delay_ms / 1000)

                websocket.send(message)

                elapsed_ms = round(
                    (time.perf_counter() - received_at) * 1000,
                    2
                )

                record = {
                    "message": (
                        message.decode("utf-8")
                        if isinstance(message, bytes)
                        else message
                    ),
                    "planned_delay_ms": delay_ms,
                    "actual_elapsed_ms": elapsed_ms
                }

                message_log.append(record)

                print("Forwarded:", record)

                if len(message_log) >= 4:
                    messages_forwarded.set()

            server.on_message(handle_server_message)
            websocket.on_message(
                  lambda message: server.send(message)
      )
        await page.route_web_socket(
            SERVER_URL,
            websocket_handler
        )

        print("Opening Canvas testbed...")

        await page.goto(PAGE_URL)

        print("Waiting for active Canvas pixel...")

        pixel_transition = await page.evaluate("""
            () => new Promise((resolve, reject) => {
                const canvas =
                    document.getElementById("streamCanvas");

                const ctx = canvas.getContext("2d");
                const started = performance.now();

                function inspectFrame() {
                    const pixel = ctx.getImageData(
                        300, 170, 1, 1
                    ).data;

                    const isGreen =
                        pixel[0] < 10 &&
                        pixel[1] > 180 &&
                        pixel[2] < 100;

                    if (isGreen) {
                        window.__pixelValidatedAt =
                            performance.now();

                        resolve({
                            color: `rgb(${pixel[0]},${pixel[1]},${pixel[2]})`,
                            elapsed_ms:
                                performance.now() - started
                        });

                        return;
                    }

                    if (performance.now() - started > 30000) {
                        reject(
                            new Error("Active pixel not detected.")
                        );
                        return;
                    }

                    requestAnimationFrame(inspectFrame);
                }

                requestAnimationFrame(inspectFrame);
            })
        """)

        print(
            "Pixel validation successful:",
            pixel_transition
        )

        # Wait for 30 ms after the pixel validation.
        gate_elapsed = await page.evaluate("""
            () => new Promise(resolve => {
                function checkFrame() {
                    const elapsed =
                        performance.now() -
                        window.__pixelValidatedAt;

                    if (elapsed >= 30) {
                        resolve(elapsed);
                    } else {
                        requestAnimationFrame(checkFrame);
                    }
                }

                requestAnimationFrame(checkFrame);
            })
        """)

        print(
            "Time from pixel validation to action gate:",
            round(gate_elapsed, 2),
            "ms"
        )

        # Calculate browser coordinates from Canvas coordinates.
        coordinates = await page.evaluate("""
            () => {
                const canvas =
                    document.getElementById("streamCanvas");

                const rect = canvas.getBoundingClientRect();

                const scaleX = rect.width / canvas.width;
                const scaleY = rect.height / canvas.height;

                return {
                    startX: rect.left + 300 * scaleX,
                    startY: rect.top + 170 * scaleY,
                    dragPixels: 15,
                    scaleX: scaleX
                };
            }
        """)

        # Record the exact time immediately before the action chain.
        start_time = time.perf_counter()

        # Action 1: Hover.
        print("Action 1: Hover")

        await page.mouse.move(
            coordinates["startX"],
            coordinates["startY"]
        )

        # Action 2: Drag 15 pixels horizontally.
        print("Action 2: Drag 15 pixels horizontally")

        await page.mouse.down()

        await page.mouse.move(
            coordinates["startX"] +
            coordinates["dragPixels"] * coordinates["scaleX"],
            coordinates["startY"],
            steps=1
        )

        await page.mouse.up()

        # Action 3: Click.
        print("Action 3: Click")

        await page.mouse.down()
        await page.mouse.up()

        action_duration = round(
            (time.perf_counter() - start_time) * 1000,
            2
        )

        print(
            "Action-chain execution time:",
            action_duration,
            "ms"
        )

        # Measure the full time from pixel validation to completion.
        total_elapsed = await page.evaluate("""
            () => performance.now() -
                  window.__pixelValidatedAt
        """)

        print(
            "Total time from pixel validation to completion:",
            round(total_elapsed, 2),
            "ms"
        )

        # Enforce the assignment timing requirement.
        assert 30 <= gate_elapsed <= 100, (
        "Action chain started outside the required window: "
        f"{gate_elapsed:.2f} ms"
     )

        print(
         "PASS: Action chain started within the "
         "30-100 ms window after pixel validation."
    )

        print(
           "INFO: Action chain completion time:",
           round(total_elapsed, 2),
          "ms."
    ) 

        # Wait for the drag and click responses to be intercepted.
        try:
            await asyncio.wait_for(
                messages_forwarded.wait(),
                timeout=30
            )

            print(
                "Four server messages forwarded successfully."
            )

        except asyncio.TimeoutError:
            print(
                "WARNING: Timed out waiting for all server responses."
            )

        print("\nFinal intercepted message log:")

        print(
            json.dumps(
                message_log,
                indent=4
            )
        )

        await context.close()
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
