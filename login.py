import os
import json
import time
import logging
from datetime import datetime
from dotenv import load_dotenv
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from setupdriver import LoggedChromeDriver, get_chrome_options
from report import send_whatsapp_message
from utils import findElement

# ----------------------------
# CONFIG
# ----------------------------
load_dotenv()
BASE_URL = os.getenv("BASE_URL")
CHAT_ID = os.getenv("CHAT_ID")
ERROR_CHAT_ID = os.getenv("ERROR_CHAT_ID")
SLOW_WIDGET_THRESHOLD_SEC = 5

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# ----------------------------
# LOGIN
# ----------------------------
login_data = {
    "email": "sharman.iqbal+dev21@gmail.com",
    "password": "abcd@123"
}

def login_user(driver, item):
    try:
        driver.get(BASE_URL)
        time.sleep(2)
        logging.info("Enter email")
        email = findElement(driver, 'data-testing-id', 'email_login')
        email.send_keys(item['email'])
        logging.info("Enter password")
        password = findElement(driver, 'data-testing-id', 'Password_login')
        password.send_keys(item['password'])
        logging.info("Click login")
        login_btn = findElement(driver, 'data-testing-id', 'login_btn_login')
        login_btn.click()
        time.sleep(5)
        logging.info("✅ Login successful")
        return True
    except Exception as e:
        logging.error(f"❌ Login failed: {e}")
        return False

# ----------------------------
# FILTER API
# ----------------------------
def is_tradergpt_widget_api(url):
    if not url:
        return False
    url = url.lower()
    if not url.startswith("https://marketsdata-prod-ff.traderverse.io/api/v1/"):
        return False
    if any(ext in url for ext in [".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"]):
        return False
    return True

# ----------------------------
# CAPTURE WIDGET APIs
# ----------------------------
def capture_widget_apis(driver):
    logs = driver.get_log("performance")
    request_map = {}
    final_entries = []
    seen_urls = set()

    for entry in logs:
        try:
            message_json = json.loads(entry["message"])
            message = message_json.get("message")
            if not message:
                continue

            method = message.get("method")
            params = message.get("params", {})

            if method == "Network.requestWillBeSent":
                request_id = params.get("requestId")
                url = params.get("request", {}).get("url")
                if url and is_tradergpt_widget_api(url):
                    request_map[request_id] = {
                        "url": url,
                        "start_time": time.perf_counter()
                    }

            elif method == "Network.responseReceived":
                request_id = params.get("requestId")
                if request_id in request_map:
                    data = request_map.pop(request_id)
                    response_time_ms = round((time.perf_counter() - data["start_time"]) * 1000, 2)
                    response_time_sec = round(response_time_ms / 1000, 2)
                    if data["url"] not in seen_urls:
                        seen_urls.add(data["url"])
                        final_entries.append({
                            "api": data["url"],
                            "response_time_sec": response_time_sec,
                            "response_time_ms": response_time_ms
                        })
        except Exception as e:
            logging.debug(f"Skipped log entry: {e}")
            continue

    logging.info(f"🟢 Captured {len(final_entries)} unique widget APIs")
    return final_entries
# ----------------------------
# GENERATE WIDGET API LIST
# ----------------------------
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import ElementClickInterceptedException, StaleElementReferenceException
import time
import logging

def safe_click(driver, element, retries=3):
    """Click element safely with JS fallback if intercepted."""
    for i in range(retries):
        try:
            element.click()
            return True
        except (ElementClickInterceptedException, StaleElementReferenceException):
            try:
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", element)
                driver.execute_script("arguments[0].click();", element)
            except:
                pass
            time.sleep(1)
    return False

def generate_widget_api_list(driver):
    all_api_entries = []
    seen_urls = set()
    processed_symbols = set()
    stable_rounds = 0

    logging.info("🌀 Step 1: Opening Conversation Sidebar...")

    # STEP 1 — Open Sidebar
    try:
        sidebar = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "[data-testing-id='Conversation_sidebar']"))
        )
        safe_click(driver, sidebar)
        time.sleep(2)
        logging.info("✅ Sidebar opened")
    except Exception as e:
        logging.error(f"❌ Failed to open sidebar: {e}")
        return []

    logging.info("🌀 Step 2: Clicking Add (+) button...")

    # STEP 2 — Open Add Panel
    try:
        add_btn = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "[data-testing-id='AddButton_gptChatWindow']"))
        )
        safe_click(driver, add_btn)
        time.sleep(2)
        logging.info("✅ Add button clicked")
    except Exception as e:
        logging.error(f"❌ Failed to click Add button: {e}")
        return []

    logging.info("🌀 Step 3: Processing all cards dynamically...")

    while stable_rounds < 5:
        # Fetch fresh list of cards each loop
        try:
            cards = driver.find_elements(By.CSS_SELECTOR, "h3[data-testing-id='selectedBrandnameTabRightSidebar']")
        except:
            cards = []

        new_found = False

        for card in cards:
            try:
                symbol = card.text.split("\n")[0].strip()
            except StaleElementReferenceException:
                continue

            if symbol in processed_symbols:
                continue

            processed_symbols.add(symbol)
            new_found = True

            try:
                safe_click(driver, card)
                logging.info(f"🔹 Capturing APIs for: {symbol}")
                time.sleep(2)

                entries = capture_widget_apis(driver)
                new_count = 0
                for e in entries:
                    if e["api"] not in seen_urls:
                        seen_urls.add(e["api"])
                        all_api_entries.append(e)
                        new_count += 1

                logging.info(f"✅ {new_count} new APIs added for {symbol}")

                # Reopen Add panel for next card
                add_btn = WebDriverWait(driver, 10).until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, "[data-testing-id='AddButton_gptChatWindow']"))
                )
                safe_click(driver, add_btn)
                time.sleep(1)

            except Exception as e:
                logging.error(f"❌ Failed for {symbol}: {e}")

        # Scroll inside Add panel to load more cards
        driver.execute_script("""
            let containers = [...document.querySelectorAll('div')].filter(
                el => el.scrollHeight > el.clientHeight
            );
            if(containers.length > 0){
                containers[0].scrollBy(0, 800);
            }
        """)
        time.sleep(1)

        # Check if any new cards found in this round
        if not new_found:
            stable_rounds += 1
        else:
            stable_rounds = 0

    logging.info(f"🟢 Total symbols processed: {len(processed_symbols)}")
    logging.info(f"🟢 FINAL unique APIs captured: {len(all_api_entries)}")
    return all_api_entries
# ----------------------------
# SEND WHATSAPP
# ----------------------------
def send_whatsapp_message_chunked(chat_id, message, chunk_size=40):
    lines = message.split("\n")
    total_chunks = (len(lines) + chunk_size - 1) // chunk_size
    for i in range(total_chunks):
        chunk = "\n".join(lines[i*chunk_size:(i+1)*chunk_size])
        if chunk.strip():
            try:
                send_whatsapp_message(chat_id.strip(), chunk)
                logging.info(f"✅ WhatsApp chunk {i+1}/{total_chunks} sent")
            except Exception as e:
                logging.error(f"❌ WhatsApp failed: {e}")

def send_tradergpt_whatsapp_report(api_list):
    warnings = []
    normal = []

    for entry in api_list:
        line = f"{entry['api']} | {entry['response_time_sec']} sec | {entry['response_time_ms']} ms"
        if entry["response_time_sec"] > SLOW_WIDGET_THRESHOLD_SEC:
            warnings.append(f"⚠ {line}")
        else:
            normal.append(line)

    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    if warnings:
        msg_warn = f"⚠ TraderGPT Slow Widgets\n🕒 {now}\n\n" + "\n".join(warnings)
        send_whatsapp_message_chunked(ERROR_CHAT_ID, msg_warn)

    if normal:
        msg_norm = f"🟢 TraderGPT All Widgets\n🕒 {now}\n\n" + "\n".join(normal)
        send_whatsapp_message_chunked(CHAT_ID, msg_norm)

# ----------------------------
# MAIN SCRIPT
# ----------------------------
if __name__ == "__main__":
    driver = LoggedChromeDriver(
        service=Service(ChromeDriverManager().install()),
        options=get_chrome_options()
    )
    driver.set_window_size(1920, 1080)

    try:
        if not login_user(driver, login_data):
            driver.quit()
            exit(1)

        time.sleep(5)  # wait for conversation page

        # Generate widget API list
        api_list = generate_widget_api_list(driver)

        # Save combined API list
        os.makedirs("network_logs", exist_ok=True)
        file_path = f"network_logs/tradergpt_widget_api_list.json"
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(api_list, f, indent=2, ensure_ascii=False)
        logging.info(f"✅ Combined API list saved: {file_path}")

        # Send WhatsApp report
        send_tradergpt_whatsapp_report(api_list)

    finally:
        driver.quit()
        logging.info("✅ Driver closed")