
import asyncio
from playwright.async_api import async_playwright

PAGE_URL = "http://127.0.0.1:8000/"


async def wait_for_canvas_target(page, previous_center_x=None):
    """
    Use browser requestAnimationFrame to detect the green Canvas target.

    If previous_center_x is provided, wait until the target has moved
    exactly 15 Canvas pixels from its previous position.
    """

    return await page.evaluate(
        """({ previousCenterX }) => {
            return new Promise((resolve, reject) => {
                const canvas = document.getElementById("streamCanvas");

                if (!canvas) {
                    reject(new Error("Canvas element not found."));
                    return;
                }

                const ctx = canvas.getContext("2d");

                if (!ctx) {
                    reject(new Error("Canvas 2D context unavailable."));
                    return;
                }

                const startTime = performance.now();
                const timeoutMs = 10000;

                let frameCount = 0;
                let sawGrayLoading = false;

                function scanCanvas() {
                    const image = ctx.getImageData(
                        0, 0, canvas.width, canvas.height
                    );

                    let minX = canvas.width;
                    let minY = canvas.height;
                    let maxX = -1;
                    let maxY = -1;

                    let grayPixelCount = 0;

                    for (let y = 0; y < canvas.height; y++) {
                        for (let x = 0; x < canvas.width; x++) {
                            const index =
                                (y * canvas.width + x) * 4;

                            const red = image.data[index];
                            const green = image.data[index + 1];
                            const blue = image.data[index + 2];

                            // Detect gray loading-state pixels.
                            if (
                                Math.abs(red - green) < 8 &&
                                Math.abs(green - blue) < 8 &&
                                red >= 90 &&
                                red <= 150
                            ) {
                                grayPixelCount++;
                            }

                            // Detect the active green rectangle.
                            if (
                                red < 10 &&
                                green > 180 &&
                                blue < 100
                            ) {
                                minX = Math.min(minX, x);
                                minY = Math.min(minY, y);
                                maxX = Math.max(maxX, x);
                                maxY = Math.max(maxY, y);
                            }
                        }
                    }

                    if (grayPixelCount > 0) {
                        sawGrayLoading = true;
                    }

                    if (maxX === -1) {
                        return null;
                    }

                    return {
                        minX,
                        minY,
                        maxX,
                        maxY,
                        centerX: (minX + maxX) / 2,
                        centerY: (minY + maxY) / 2
                    };
                }

                function checkFrame() {
                    frameCount++;

                    if (performance.now() - startTime > timeoutMs) {
                        reject(
                            new Error(
                                "Timed out waiting for Canvas target. " +
                                "Frames checked: " + frameCount
                            )
                        );
                        return;
                    }

                    let target;

                    try {
                        target = scanCanvas();
                    } catch (error) {
                        reject(error);
                        return;
                    }

                    if (target !== null) {
                        const movement = previousCenterX === null
                            ? null
                            : target.centerX - previousCenterX;

                        const targetFound =
                            previousCenterX === null ||
                            movement === 15;

                        if (targetFound) {
                            resolve({
                                ...target,
                                frameCount,
                                sawGrayLoading,
                                movement
                            });
                            return;
                        }
                    }

                    requestAnimationFrame(checkFrame);
                }

                requestAnimationFrame(checkFrame);
            });
        }""",
        {"previousCenterX": previous_center_x}
    )


async def convert_to_screen_coordinates(page, target):
    """Convert Canvas pixel coordinates into browser coordinates."""

    return await page.evaluate(
        """(target) => {
            const canvas = document.getElementById("streamCanvas");
            const rect = canvas.getBoundingClientRect();

            const scaleX = rect.width / canvas.width;
            const scaleY = rect.height / canvas.height;

            return {
                x: rect.left + target.centerX * scaleX,
                y: rect.top + target.centerY * scaleY,
                scaleX,
                scaleY
            };
        }""",
        target
    )


async def main():
    async with async_playwright() as playwright:
        print("Launching Chromium...")

        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.add_init_script("""
            (() => {
                window.__canvasPixelHistory = [];

                function observeCanvas() {
                    const canvas = document.querySelector("canvas");

                    if (canvas && canvas.width > 300 && canvas.height > 170) {
                        const ctx = canvas.getContext("2d");

                        if (ctx) {
                            const pixel = Array.from(
                                ctx.getImageData(300, 170, 1, 1).data
                            );

                            let state = "other";

                            if (
                                pixel[0] >= 90 &&
                                pixel[0] <= 140 &&
                                Math.abs(pixel[0] - pixel[1]) <= 10 &&
                                Math.abs(pixel[1] - pixel[2]) <= 10
                         ) {
                            state = "loading-gray";
                        } else if (
                                pixel[0] <= 30 &&
                                pixel[1] >= 150 &&
                                pixel[2] >= 50 &&
                                pixel[2] <= 130
                      ) {
                           state = "active-green";
                 }

                            window.__canvasPixelHistory.push({
                                state: state,
                                rgb: pixel,
                                time: performance.now()
                            });
                        }
                    }

                    requestAnimationFrame(observeCanvas);
                }

                requestAnimationFrame(observeCanvas);
            })();
        """)
        print("Opening Canvas testbed...")
        await page.goto(PAGE_URL)
        await page.wait_for_timeout(500)
        print(
            "Waiting for active target using "
            "requestAnimationFrame..."
        )

        initial_target = await wait_for_canvas_target(page)
        pixel_history = await page.evaluate(
            "() => window.__canvasPixelHistory"
        )

        observed_states = [
            item["state"] for item in pixel_history
        ]

        print("Canvas pixel state history:", observed_states)
        print(
            "First 10 pixel samples:",
            pixel_history[:10]
        )
        assert "loading-gray" in observed_states, (
            "FAIL: Gray loading state was not observed."
        )

        assert "active-green" in observed_states, (
            "FAIL: Green active state was not observed."
        )

        gray_index = observed_states.index("loading-gray")
        green_index = observed_states.index("active-green")

        assert gray_index < green_index, (
            "FAIL: Gray loading was not observed before green active."
        )

        print(
            "PASS: Gray loading pixel was observed before "
            "green active pixel."
        )
        print("Initial Canvas target:", initial_target)
        print("Animation frames checked:", initial_target["frameCount"])
        print(
            "Gray loading pixels observed:",
            initial_target["sawGrayLoading"]
        )

        screen = await convert_to_screen_coordinates(
            page, initial_target
        )

        print("Calculated browser coordinates:", screen)

        # Validate the current target pixel and record its timestamp.
        validation = await page.evaluate("""
            () => {
                const canvas = document.querySelector("canvas");
                const ctx = canvas.getContext("2d");

                const pixel = Array.from(
                    ctx.getImageData(300, 170, 1, 1).data
                );

                const isGreen =
                    pixel[0] <= 30 &&
                    pixel[1] >= 150 &&
                    pixel[2] >= 50 &&
                    pixel[2] <= 130;

                return {
                    isGreen: isGreen,
                    pixel: pixel,
                    timestamp: performance.now()
                };
            }
        """)

        assert validation["isGreen"], (
            "Target pixel was not green at interaction validation."
        )

        print("Pixel validation:", validation)

        # Wait 50 ms after successful pixel validation.
        await page.wait_for_timeout(50)

        action_start = await page.evaluate(
            "() => performance.now()"
        )

        validation_delay = action_start - validation["timestamp"]

        print(
            "Time from pixel validation to action start:",
            round(validation_delay, 2),
            "ms"
        )

        assert 30 <= validation_delay <= 100, (
            f"Expected 30-100 ms, got {validation_delay:.2f} ms."
        )

        print("Action: Hover over detected target")
        await page.mouse.move(screen["x"], screen["y"])

        drag_distance = 15
        browser_drag_distance = drag_distance * screen["scaleX"]

        print("Action: Drag 15 Canvas pixels horizontally")

        await page.mouse.move(
            screen["x"],
            screen["y"]
        )

        await page.mouse.down()

        await page.mouse.move(
            screen["x"] + browser_drag_distance,
            screen["y"],
            steps=1
        )

        await page.mouse.up()

        print(
            "Waiting for updated target using "
            "requestAnimationFrame..."
        )

        updated_target = await wait_for_canvas_target(
            page,
            previous_center_x=initial_target["centerX"]
        )

        print("Updated Canvas target:", updated_target)

        actual_movement = (
            updated_target["centerX"] -
            initial_target["centerX"]
        )

        print("Detected horizontal movement:", actual_movement)

        updated_screen = await convert_to_screen_coordinates(
            page, updated_target
        )

        print("Updated browser coordinates:", updated_screen)

        print("Action: Click the recalculated target")

        await page.mouse.move(
            updated_screen["x"],
            updated_screen["y"]
        )

        await page.mouse.down()
        await page.mouse.up()

        # Verify that the click reached the application server.
        await page.wait_for_function(
            """() => window.getCanvasTestState &&
                window.getCanvasTestState().balance === 990""",
            timeout=5000
        )

        final_state = await page.evaluate(
            "() => window.getCanvasTestState()"
        )

        print("Final application state:", final_state)

        assert final_state["balance"] == 990, (
            "Click was not processed correctly. "
            f"Balance: {final_state['balance']}"
        )

        print("PASS: Click action processed by the application.")
        print("PASS: Balance decreased from 1000 to 990.")

        print(
            "PASS: Browser-side requestAnimationFrame "
            "pixel detection succeeded."
        )

        print(
            "PASS: Target moved exactly 15 Canvas pixels."
        )

        await page.screenshot(
            path="evidence/Q1_request_animation_frame.png",
            full_page=True
   )   

        print(
            "Screenshot saved to "
            "evidence/Q1_request_animation_frame.png"
        )

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
