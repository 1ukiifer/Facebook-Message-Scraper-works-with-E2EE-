import asyncio
import json
import os
import random
import hashlib
import time
from datetime import datetime
from playwright.async_api import async_playwright, Playwright, BrowserContext, Page

# --- Configuration ---
DEFAULT_THREAD_ID = "Please_Update_With_Your_Thread_ID"  # Placeholder
USER_DATA_DIR = "./fb_session"
BACKUP_FILE = "messages_backup.json"
SCROLL_DELTA_Y = -800
MAX_NO_NEW_MESSAGES_SCROLLS = 15
SAVE_INTERVAL = 50

# --- Helper Functions ---

def get_message_hash(sender: str, timestamp: str, text: str, reply_to: str = None) -> str:
    """Generates a stable hash for a message based on its content."""
    # Format must match EXACTLY between loading and saving
    content = f"TXT:{text}|META:{timestamp}|REPLY:{reply_to}"
    return hashlib.sha256(content.encode()).hexdigest()

async def human_delay(min_seconds: float = 1.5, max_seconds: float = 3.0):
    """Sleeps for a random amount of time to mimic human behavior."""
    delay = random.uniform(min_seconds, max_seconds)
    await asyncio.sleep(delay)

async def auto_save_messages(messages: list, filepath: str):
    """Saves the scraped messages to a JSON file."""
    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(messages, f, indent=2, ensure_ascii=False)
        print(f"✅ Auto-saved {len(messages)} messages to {filepath}")
    except Exception as e:
        print(f"❌ Error saving messages: {e}")

async def scrape_messenger_thread(thread_id: str):
    """Main function to scrape a Facebook Messenger thread."""
    
    async with async_playwright() as playwright:
        # Launch persistent context
        print(f"🚀 Launching browser with persistent context: {USER_DATA_DIR}")
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir=USER_DATA_DIR,
            headless=False,  # Must be visible for manual login
            args=["--disable-blink-features=AutomationControlled"], # Basic anti-detection
            viewport={"width": 1280, "height": 800}
        )
        
        page = context.pages[0] if context.pages else await context.new_page()
        
        # Navigate to Messenger
        target_url = f"https://www.facebook.com/messages/e2ee/t/{thread_id}/" if thread_id != DEFAULT_THREAD_ID else "https://www.facebook.com/messages/"
        print(f"🌐 Navigating to: {target_url}")
        await page.goto(target_url)

        # Update instructions for generic thread ID
        print("\n" + "="*50)
        print("🛑  MANUAL INTERACTION REQUIRED  🛑")
        print("="*50)
        print("1. Log in to Facebook if needed.")
        print("2. Enter your E2EE Secure Storage PIN if prompted.")
        print("3. Ensure the correct chat thread is open and visible.")
        if thread_id == DEFAULT_THREAD_ID:
             print("   (You didn't specify a thread ID, so navigate to it manually now)")
        print("\n👉 Press ENTER in this terminal when you are ready to start scraping...")
        input() # Wait for user signal
        print("✅ Starting scrape process...")
        
        # --- Scrape Loop Initialization ---
        scraped_messages = []
        seen_message_hashes = set()
        # Map hash -> sender to allow re-processing of Unknown senders
        existing_senders = {} 
        no_new_messages_count = 0
        total_scrolls = 0

        # Try to load existing backup to avoid re-scraping and duplicates
        if os.path.exists(BACKUP_FILE):
            try:
                with open(BACKUP_FILE, 'r', encoding='utf-8') as f:
                    existing_data = json.load(f)
                    if isinstance(existing_data, list):
                        scraped_messages = existing_data
                        for msg in scraped_messages:
                            # Reconstruct hash using UNIFIED logic
                            msg_hash = get_message_hash(
                                msg.get('sender_guessed', 'Unknown'), 
                                msg.get('meta', 'Unknown'), 
                                msg.get('text', ''),
                                msg.get('reply_to')
                            )
                            seen_message_hashes.add(msg_hash)
                            existing_senders[msg_hash] = msg.get('sender_guessed', 'Unknown')
                            
                            # Also add the saved hash if present
                            if 'hash' in msg:
                                seen_message_hashes.add(msg['hash'])
                                existing_senders[msg['hash']] = msg.get('sender_guessed', 'Unknown')
                        print(f"📂 Loaded {len(scraped_messages)} existing messages from backup.")
            except Exception as e:
                print(f"⚠️ Could not load existing backup: {e}")

        
        try:
            while True:
                # 1. Capture Visible Messages
                # Locate message rows using ARIA roles for robustness (dynamic selectors)
                message_candidates = await page.locator("div[role='row']").all()
                if not message_candidates:
                     message_candidates = await page.locator("div[data-testid='message-container']").all()

                new_messages_found_in_this_scroll = 0
                print(f"Found {len(message_candidates)} visible message rows...")
                new_in_round = []

                # We iterate in reverse order (bottom to top) to naturally capture the "newest" messages first 
                # in the current view? No, the list is DOM order (top to bottom).
                # Newest messages are at the bottom.
                # When we scroll UP, we reveal older messages at the TOP.
                
                current_view_messages = []

                # Track the last known sender to propagate to subsequent messages in the same group 
                # (Messenger often groups messages and only shows the avatar once)
                last_sender_in_view = "Unknown"

                for row in message_candidates:
                    try:
                        # Attempt to find the text bubble. 
                        text_element = row.locator("div[dir='auto']").first
                        if await text_element.count() > 0:
                            text_content = await text_element.inner_text()
                        else:
                            continue # Skip empty/system rows

                        # Initialize metadata variables
                        sender = "Unknown"
                        timestamp = "Unknown"
                        is_reply = False
                        msg_id = None
                        reply_to_text = None
                        



                        # --- Sender/Timestamp Extraction ---
                        
                        # DEBUG: Removed heavy print, but kept logic
                        # aria_label_debug = await row.get_attribute("aria-label") or ""
                        # print(f"\n[DEBUG ROW] Text: '{text_content[:30]}...' | Aria: '{aria_label_debug}'")
                        
                        # --- Spatial Check for Sender (Right-aligned = You) ---
                        is_definitely_not_you = False
                        
                        if text_element:
                            # Check if the message bubble is on the right side of the screen
                            try:
                                box = await text_element.bounding_box()
                                viewport = page.viewport_size
                                if box and viewport:
                                    # DEBUG: Print spatial info
                                    print(f"[DEBUG SPATIAL] Text: '{text_content[:20]}...' | X: {box['x']} | Width: {viewport['width']}")
                                    
                                    # RIGHT SIDE -> LIKELY YOU (> 50%)
                                    if box['x'] > (viewport['width'] * 0.5): 
                                        sender = "You"
                                        print("  -> Spatial Check: Detected 'You' (Right Aligned)")
                                    
                                    # LEFT SIDE -> NOT YOU (< 40%)
                                    elif box['x'] < (viewport['width'] * 0.4):
                                        is_definitely_not_you = True
                                        # print("  -> Spatial Check: Detected 'NOT You' (Left Aligned)")
                            except:
                                pass

                        # Strategy 0: Check for "You sent" / "Bạn đã gửi" in HTML
                        # REMOVED "Seen by" / "Đã xem" as they cause false positives in Group Chats
                        try:
                            row_html = await row.inner_html()
                            if "You sent" in row_html or "Bạn đã gửi" in row_html:
                                sender = "You"
                        except:
                            pass
                        
                        if is_definitely_not_you and sender == "You":
                             sender = "Unknown"

                        # Strategy 1: Parse aria-label (If Strategy 0/Spatial failed)
                        if sender == "Unknown":
                            aria_label = await row.get_attribute("aria-label")
                            
                            # Fallback: Check children for aria-label if row doesn't have it
                            if not aria_label:
                                 potential = await row.locator("[aria-label*='Message from'], [aria-label*='Tin nhắn từ']").all()
                                 if potential:
                                     aria_label = await potential[0].get_attribute("aria-label")

                            if aria_label:
                                timestamp = aria_label 
                                lower_label = aria_label.lower()
                                if "message from" in lower_label:
                                    try:
                                        start = lower_label.find("from ") + 5
                                        end = lower_label.find(" at ", start)
                                        if start > 4 and end > start:
                                             sender = aria_label[start:end]
                                        else:
                                             sender = aria_label.split(" at ")[0].replace("Message from ", "")
                                    except:
                                        pass
                                elif "tin nhắn từ" in lower_label:
                                     try:
                                        # Vietnamese parsing: "Tin nhắn từ [Name] lúc [Time]"
                                        start = lower_label.find("từ ") + 3
                                        end = lower_label.find(" lúc ", start)
                                        if start > 2 and end > start:
                                             sender = aria_label[start:end]
                                     except:
                                        pass

                        # Strategy 2.5: Look for explicit sender name in top-level span (found in debug dump)
                        # CRITICAL FIX: Iterate through ALL gridcells, not just the first one
                        gridcells = await row.locator("div[role='gridcell']").all()
                        if sender == "Unknown" and is_definitely_not_you:
                            for gridcell in gridcells:
                                try:
                                    # Look for direct child span via CSS (more robust)
                                    possible_name_span = gridcell.locator("> span").first
                                    if await possible_name_span.count() > 0:
                                        name = await possible_name_span.inner_text()
                                        if name and len(name) < 50:
                                            sender = name
                                            break # Found name, stop looking
                                except:
                                    pass
                        
                        # Strategy 2.6: Look for "X replied to you" header (h5 tag)
                        try:
                            header = row.locator("h5").first
                            if await header.count() > 0:
                                header_text = await header.inner_text()
                                # h5 is a strong indicator of a reply
                                if "đã trả lời" in header_text or "replied to" in header_text:
                                    is_reply = True
                                    
                                if sender == "Unknown" and is_definitely_not_you:
                                    if "đã trả lời" in header_text:
                                        sender = header_text.split("đã trả lời")[0].strip()
                                    elif "replied to" in header_text:
                                        sender = header_text.split("replied to")[0].strip()
                                    elif len(header_text) < 50:
                                         sender = header_text # Fallback, might be just name
                        except:
                            pass

                        # Strategy 3: Look for Avatar Image (If still Unknown)
                        if sender == "Unknown":
                            # Try finding an image with alt text
                            imgs = await row.locator("img").all()
                            for img in imgs:
                                alt = await img.get_attribute("alt")
                                # Blacklist typical UI alt texts (Lower cased for robustness)
                                blacklist = ["seen by", "đã xem", "hình ảnh gốc", "tin nhắn thoại", "gửi", "enter", "original image", "nhập", "bấm"]
                                if alt and len(alt) > 1:
                                    alt_lower = alt.lower()
                                    if not any(b in alt_lower for b in blacklist):
                                        sender = alt
                                        break
                                    # else:
                                    #    print(f"[DEBUG] Rejected Alt: {alt}")
                            
                            # Try role="img" divs
                            if sender == "Unknown":
                                img_divs = await row.locator("div[role='img']").all()
                                for div in img_divs:
                                    label = await div.get_attribute("aria-label")
                                    if label:
                                        label_lower = label.lower()
                                        blacklist = ["seen by", "đã xem", "hình ảnh gốc", "tin nhắn thoại", "gửi", "enter", "nhập", "bấm"]
                                        if not any(b in label_lower for b in blacklist):
                                            sender = label
                                            break
                        
                        # Strategy 4: Propagate Sender (If still Unknown)
                        # CRITICAL FIX: Only propagate if we didn't just determine it's DEFINITELY NOT the previous sender
                        if sender == "Unknown" and last_sender_in_view != "Unknown":
                            if last_sender_in_view == "You" and is_definitely_not_you:
                                # Start of a new block by someone else (Left aligned)
                                pass 
                            else:
                                sender = last_sender_in_view
                        
                        # Update last_sender for next iteration if we found one
                        if sender != "Unknown":
                            last_sender_in_view = sender
                        elif is_definitely_not_you and last_sender_in_view == "You":
                            # If we are sure it's not you, but don't know who, reset last sender so we don't propagate "You"
                            last_sender_in_view = "Unknown"
                            
                        # DEBUG: Dump unknown messages from "Them" to inspect structure
                        if sender == "Unknown" and is_definitely_not_you:
                            try:
                                # Overwrite file to capture the latest unknown message structure
                                print(f"[DEBUG] Dumping HTML for Unknown Sender message: {text_content[:20]}...")
                                row_html_debug = await row.inner_html()
                                with open("debug_unknown_sender.html", "w", encoding="utf-8") as f:
                                    f.write(row_html_debug)
                            except:
                                pass

                        # --- Reply Detection ---
                        reply_to_text = None
                        is_reply = False
                        
                        try:
                            # DEBUG: Check HTML for reply indicators if needed
                            # row_html_debug = await row.inner_html()
                            try:
                                # Method A: Specific Labels or Roles
                                # Check for blockquote or specific reply structure first
                                reply_quote = row.locator("blockquote, [role='blockquote']").first
                                if await reply_quote.count() > 0:
                                    is_reply = True
                                    reply_to_text = await reply_quote.inner_text()
                                
                                if not is_reply:
                                    # Method B: Look for text explicitly saying "Replying to"
                                    indic = row.locator("text=Replying to, text=Đang trả lời, text=Trả lời").first
                                    if await indic.count() > 0:
                                        # Get parent text or sibling
                                        parent_text = await indic.locator("xpath=..").inner_text()
                                        # Filter out simple "Trả lời" buttons
                                        if len(parent_text) > 10: 
                                            is_reply = True
                                            reply_to_text = parent_text.replace("Replying to", "").replace("Đang trả lời", "").replace("Trả lời", "").strip()

                                if not reply_to_text:
                                    # Method C: Look for "Tin nhắn gốc" / "Original message" label (New Robust Strategy)
                                    original_label = row.locator("div:text-is('Tin nhắn gốc:'), div:text-is('Original message:')").first
                                    if await original_label.count() > 0:
                                        is_reply = True
                                        reply_content = original_label.locator("~ span").first
                                        if await reply_content.count() > 0:
                                            reply_to_text = await reply_content.inner_text()
                            except:
                                pass
                        except:
                            pass

                    except:
                        # Error processing row, skip
                        pass
                
                    try:
                        # --- Deduplication Logic ---
                        # CRITICAL FIX: Always use the consistent helper function for hashing
                        # We ignore msg_id for hashing because we don't save it to the backup, causing mismatches on reload
                        
                        msg_hash = get_message_hash(sender, timestamp, text_content, reply_to_text)
                        
                        # Check strictly against seen hashes
                        if msg_hash not in seen_message_hashes:
                             msg_data = {
                                 "text": text_content,
                                 "timestamp_scraped": str(datetime.now()), # Keep this for record keeping, but NOT for hashing
                                 "meta": timestamp, # The extracted metadata
                                 "sender_guessed": sender,
                                 "is_reply": is_reply,
                                 "reply_to": reply_to_text,
                                 "hash": msg_hash
                             }
                             
                             new_in_round.append(msg_data)
                             seen_message_hashes.add(msg_hash)
                             existing_senders[msg_hash] = sender
                             
                             print(f"📥 Scraped 1 new messages.")
                             no_new_messages_count = 0
                        else:
                            # CRITICAL FIX: If message exists but sender was "Unknown", and now we know it, UPDATE IT!
                            existing_sender = existing_senders.get(msg_hash, "Unknown")
                            if existing_sender == "Unknown" and sender != "Unknown":
                                print(f"🔄 Updating existing 'Unknown' sender to '{sender}' for message: {text_content[:20]}...")
                                # Find and update in scraped_messages
                                for msg in scraped_messages:
                                    # We can match by hash if available, or reconstruct
                                    # But since we have the hash, let's use it (if stored) or reconstruct
                                    # Easier: just iterate and check
                                    curr_hash = msg.get('hash')
                                    if not curr_hash:
                                        curr_hash = get_message_hash(
                                            msg.get('sender_guessed', 'Unknown'), 
                                            msg.get('meta', 'Unknown'), 
                                            msg.get('text', ''),
                                            msg.get('reply_to')
                                        )
                                    
                                    if curr_hash == msg_hash:
                                        msg['sender_guessed'] = sender
                                        existing_senders[msg_hash] = sender # Update map
                                        no_new_messages_count = 0 # reset counter to keep scraping
                                        break
                        
                    except Exception as e:
                        # Row detached or error
                        print(f"DEBUG: Error processing row: {e}")
                        import traceback
                        traceback.print_exc()
                        continue

                # 2. Check for Termination / Scroll
                if new_in_round:
                    scraped_messages = new_in_round + scraped_messages
                    new_messages_found_in_this_scroll = len(new_in_round)
                    
                if new_messages_found_in_this_scroll > 0:
                    no_new_messages_count = 0
                    print(f"📥 Scraped {new_messages_found_in_this_scroll} new messages this round. Total: {len(scraped_messages)}")
                else:
                    no_new_messages_count += 1
                    print(f"⚠️ No new unique messages found ({no_new_messages_count}/{MAX_NO_NEW_MESSAGES_SCROLLS})")

                if no_new_messages_count >= MAX_NO_NEW_MESSAGES_SCROLLS:
                    print(f"🛑 Reached top of chat or stuck. Stopping.")
                    break

                # 3. Auto-Save
                if len(scraped_messages) % SAVE_INTERVAL == 0:
                    await auto_save_messages(scraped_messages, BACKUP_FILE)

                # 4. Scroll Up (Micro-Scroll)
                # FIX: Target the specific chat container explicitly to avoid scrolling the whole page
                # We try to find the container that holds the messages.
                
                # Strategy: Find the parent of the first visible message row, or a high-level container like [role='main']
                chat_container = page.locator("div[role='main']").first
                if await chat_container.count() == 0:
                     # Fallback specific to new FB layout
                     chat_container = page.locator("div[aria-label='Messages']").first
                
                if await chat_container.count() > 0:
                    # Move mouse to the center of the chat container to ensure wheel events are captured by it
                    # We hover over the *top* part of the container to simulate scrolling up naturally, 
                    # but center is safer for focus.
                    try:
                        await chat_container.hover(force=True)
                    except:
                        pass # If we can't hover, we'll still try the wheel
                    
                    print("📜 Scrolling up in chat container...")
                    await page.mouse.wheel(0, SCROLL_DELTA_Y)
                    total_scrolls += 1
                else:
                    # Fallback to center of screen if container detection fails
                     print("⚠️ Could not find specific chat container. Scrolling page center...")
                     viewport_size = page.viewport_size
                     if viewport_size:
                         await page.mouse.move(viewport_size['width'] / 2, viewport_size['height'] / 2)
                     await page.mouse.wheel(0, SCROLL_DELTA_Y)
                     total_scrolls += 1
                
                # 5. Wait for Loading / Throttling
                # Randomized wait
                await human_delay()
                
                # Wait for potential "Loading..." spinner to disappear
                try:
                    # Generic loading spinner selector (often role='progressbar')
                    await page.locator("[role='progressbar']").wait_for(state="detached", timeout=2000)
                except:
                    pass # It's fine if it doesn't appear

        except KeyboardInterrupt:
            print("\n🛑 User interrupted. Saving progress...")
        finally:
            await auto_save_messages(scraped_messages, BACKUP_FILE)
            print("👋 Closing browser...")
            await context.close()

if __name__ == "__main__":
    import sys
    # Allow passing thread ID as argument
    tid = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_THREAD_ID
    asyncio.run(scrape_messenger_thread(tid))
