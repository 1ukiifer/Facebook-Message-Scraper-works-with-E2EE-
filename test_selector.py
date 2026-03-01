import asyncio
from playwright.async_api import async_playwright
import os

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        file_path = f"file://{os.path.abspath('debug_reply.html')}"
        await page.goto(file_path)
        
        # Method 1: Locate the div containing "Tin nhắn gốc:" and get following span
        loc = page.locator("div:text-is('Tin nhắn gốc:') ~ span").first
        if await loc.count() > 0:
            text = await loc.inner_text()
            print(f"SUCCESS M1: {text}")
        else:
            print("FAILED M1: Selector found nothing.")

        # Method 2: Just use :has-text to get the label, then get the text of its sibling
        label = page.locator("div:text-is('Tin nhắn gốc:')").first
        if await label.count() > 0:
            parent = label.locator("..")
            span = parent.locator("span[dir='auto']").first
            if await span.count() > 0:
                 text = await span.inner_text()
                 print(f"SUCCESS M2: {text}")
            else:
                 print("FAILED M2: span inside parent not found")

        await browser.close()

asyncio.run(main())
