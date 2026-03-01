# Facebook Messenger E2EE Scraper

This is a robust Python script to scrape End-to-End Encrypted (E2EE) Facebook Messenger threads using Playwright. It handles virtual scrolling, dynamic selectors, and avoids detection by mimicking human behavior.

## Prerequisites

1.  **Python 3.8+**
2.  **Playwright Components**:
    ```bash
    pip install -r requirements.txt
    playwright install
    ```

## Finding Your Thread ID

To use this scraper, you need the generic Thread ID for the conversation you want to scrape.

1.  Open Facebook Messenger in your browser.
2.  Navigate to the E2EE conversation.
3.  Look at the URL. It should look like: `https://www.facebook.com/messages/e2ee/t/1234567890/`
4.  The number `1234567890` is your **THREAD_ID**.

## Usage

1.  Run the script:
    ```bash
    python fb_messenger_scraper.py
    ```
    *Note: You can optionally pass the Thread ID as an argument or edit the script default.*

2.  **Manual Login**:
    - A Chrome browser window will open.
    - Log in to your Facebook account manually.
    - If prompted, enter your E2EE secure storage PIN.
    - Navigate to the target conversation if not already there.

3.  **Start Scraping**:
    - Once the chat is visible on screen, go back to your terminal.
    - Press **Enter** to start the scraping process.

4.  **During Scraping**:
    - The script will automatically scroll up to load older messages.
    - It saves progress every 50 messages to `messages_backup.json` in the same directory.
    - **Do not interact with the browser window** while it is running (unless necessary to fix a stuck state, but try to avoid it).

5.  **Completion**:
    - The script stops automatically when it reaches the top of the chat or finds no new messages after 15 attempts.
    - Check `messages_backup.json` for your scraped data.

## Features

-   **Persistent Session**: Saves your login session to `./fb_session` so you don't have to log in every time.
-   **Anti-Detection**: Randomized delays and human-like scrolling.
-   **Resilience**: Uses accessibility roles (ARIA) instead of brittle CSS classes.
-   **Deduplication**: Ensures no duplicate messages are saved.
ChoCuanDoan
