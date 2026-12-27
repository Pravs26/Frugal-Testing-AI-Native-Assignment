
import asyncio
from playwright.async_api import async_playwright


async def main():
    async with async_playwright() as playwright:
        print("Launching Chromium...")

        browser = await playwright.chromium.launch(
            headless=True
        )

        print("Chromium launched successfully.")

        page = await browser.new_page()

        print("New browser page created.")

        await page.goto("http://127.0.0.1:8000/")

        print("Page title:", await page.title())

        await browser.close()

        print("Browser closed successfully.")


asyncio.run(main())

