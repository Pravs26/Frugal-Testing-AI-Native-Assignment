
import asyncio
from playwright.async_api import async_playwright


PAGE_URL = "http://127.0.0.1:8000/"
MAX_RETRIES = 3
DRAG_DISTANCE = 15


class CircuitBreaker:
    def __init__(self, max_retries=3):
        self.max_retries = max_retries
        self.failures = 0
        self.state = "CLOSED"

    def record_success(self):
        self.failures = 0
        self.state = "CLOSED"
        print("Circuit breaker: CLOSED - interaction successful.")

    def record_failure(self):
        self.failures += 1

        print(
            f"Circuit breaker: failure "
            f"{self.failures}/{self.max_retries}"
        )

        if self.failures >= self.max_retries:
            self.state = "OPEN"
            print("Circuit breaker: OPEN - stopping retries.")

    def can_attempt(self):
        return self.state != "OPEN"


async def find_green_target(page):
    """
    Scan Canvas pixels and calculate the green target's
    bounding coordinates and center.
    """
    return await page.evaluate("""
        () => {
            const canvas = document.getElementById("streamCanvas");
            const ctx = canvas.getContext("2d");

            const image = ctx.getImageData(
                0, 0, canvas.width, canvas.height
            );

            let minX = canvas.width;
            let minY = canvas.height;
            let maxX = -1;
            let maxY = -1;

            for (let y = 0; y < canvas.height; y++) {
                for (let x = 0; x < canvas.width; x++) {
                    const index = (y * canvas.width + x) * 4;

                    const red = image.data[index];
                    const green = image.data[index + 1];
                    const blue = image.data[index + 2];

                    if (red < 10 && green > 180 && blue < 100) {
                        minX = Math.min(minX, x);
                        minY = Math.min(minY, y);
                        maxX = Math.max(maxX, x);
                        maxY = Math.max(maxY, y);
                    }
                }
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
    """)


async def calculate_screen_coordinates(page, target):
    """
    Convert Canvas coordinates into browser screen coordinates.
    """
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


async def verify_target_position(page, expected_x):
    """
    Verify the target's expected position using Canvas pixels.
    """
    target = await find_green_target(page)

    if target is None:
        return False

    return abs(target["centerX"] - expected_x) <= 1


async def wait_for_target(page, expected_x, timeout=1.5):
    """
    Wait for the Canvas pixels to show the expected target position.
    """
    start = asyncio.get_running_loop().time()

    while asyncio.get_running_loop().time() - start < timeout:
        if await verify_target_position(page, expected_x):
            return True

        await asyncio.sleep(0.02)

    return False


async def safe_drag(page, breaker):
    """
    Inject a stale coordinate, detect the failed interaction,
    recalculate coordinates, and retry safely.
    """
    stale_coordinate_injected = False

    for attempt in range(1, breaker.max_retries + 1):

        if not breaker.can_attempt():
            print("Interaction blocked by open circuit.")
            return False

        print(f"\nInteraction attempt: {attempt}")

        try:
            # Step 1: Read the latest target position.
            target = await find_green_target(page)

            if target is None:
                raise RuntimeError(
                    "Active target pixel not detected."
                )

            screen = await calculate_screen_coordinates(
                page, target
            )

            print("Detected target:", target)
            print("Calculated screen coordinates:", screen)

            expected_x = target["centerX"] + DRAG_DISTANCE

            interaction_x = screen["x"]

            # Step 2: Inject an incorrect coordinate once.
            if not stale_coordinate_injected:

                interaction_x = (
                    screen["x"] + 200 * screen["scaleX"]
                )

                stale_coordinate_injected = True

                print(
                    "FAULT INJECTION: Deliberately using "
                    "an incorrect stale coordinate."
                )

            else:
                print(
                    "RECOVERY: Using freshly calculated "
                    "target coordinates."
                )

            # Step 3: Attempt the drag.
            await page.mouse.move(
                interaction_x,
                screen["y"]
            )

            await page.mouse.down()

            await page.mouse.move(
                interaction_x + DRAG_DISTANCE * screen["scaleX"],
                screen["y"],
                steps=1
            )

            await page.mouse.up()

            # Step 4: Verify the expected pixel movement.
            verified = await wait_for_target(
                page,
                expected_x
            )

            if not verified:
                raise RuntimeError(
                    "Expected target movement was not detected. "
                    "Possible stale coordinate or repaint delay."
                )

            # Step 5: Record successful recovery.
            breaker.record_success()

            print(
                "PASS: Target position verified after interaction."
            )

            return True

        except Exception as error:

            print("Interaction error:", error)

            breaker.record_failure()

            if breaker.can_attempt():

                print(
                    "Recovery: Recalculating target coordinates "
                    "before retry."
                )

                await asyncio.sleep(0.1)

    print("FAIL: Maximum retry attempts reached.")
    return False


async def main():

    async with async_playwright() as playwright:

        print("Launching Chromium...")

        browser = await playwright.chromium.launch(
            headless=True
        )

        page = await browser.new_page()

        print("Opening Canvas testbed...")

        await page.goto(PAGE_URL)

        # Wait for the active green Canvas target.
        target = None

        for attempt in range(100):

            target = await find_green_target(page)

            if target is not None:
                break

            await asyncio.sleep(0.1)

        if target is None:
            raise AssertionError(
                "Active Canvas target not found."
            )

        print("Active target detected:", target)

        breaker = CircuitBreaker(MAX_RETRIES)

        # Execute the circuit-breaker interaction.
        result = await safe_drag(page, breaker)

        assert result, (
            "Circuit-breaker interaction did not succeed."
        )

        print("\nFINAL RESULT: PASS")

        print(
            "Circuit breaker detected the injected stale "
            "coordinate, recalculated, and recovered."
        )

        print("Final circuit state:", breaker.state)
        print("Final failure count:", breaker.failures)

        # Save actual browser evidence.
        await page.screenshot(
            path="evidence/Q1_circuit_breaker.png",
            full_page=True
        )

        print(
            "Screenshot saved to "
            "evidence/Q1_circuit_breaker.png"
        )

        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
