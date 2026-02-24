import base64
import json
import logging
import datetime
import inspect
import os
import shutil
import time
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

# Set up logger to handle UTF-8 characters
logging.getLogger("urllib3.connectionpool").setLevel(logging.ERROR)
logger = logging.getLogger("TestLogger")
logger.setLevel(logging.INFO)

log_dir = "logs"
os.makedirs(log_dir, exist_ok=True)

file_handler = logging.FileHandler(f"test_log.log", encoding="utf-8")
log_format = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
file_handler.setFormatter(log_format)
logger.addHandler(file_handler)

def get_chrome_options():
    """
    Returns a pre-configured Chrome Options object.
    """
    chrome_options = Options()
    # prefs = {
    #     "profile.managed_default_content_settings.images": 2,
    #     "profile.managed_default_content_settings.stylesheets": 2
    # }
    # chrome_options.add_experimental_option("prefs", prefs)
    chrome_options.add_argument("--disable-extensions")
    # options.add_argument("--auto-open-devtools-for-tabs") 
    chrome_options.add_argument("--log-level=3") 
    chrome_options.add_argument("--silent")
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--remote-debugging-port=9222")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--window-size=1920,1080")
    chrome_options.set_capability("goog:loggingPrefs", {"performance": "ALL"})

    return chrome_options
def get_response_body(driver, request_id):
    for _ in range(2):  # try twice
        try:
            result = driver.execute_cdp_cmd("Network.getResponseBody", {"requestId": request_id})
            body = result.get("body", "")
            if result.get("base64Encoded", False):
                body = base64.b64decode(body).decode("utf-8")
            try:
                return json.loads(body)
            except json.JSONDecodeError:
                return body  # Return raw if not JSON
        except Exception as e:
            last_error = e
            time.sleep(0.5)  # brief pause
    
    if "No resource with given identifier found" in str(last_error):
        logger.debug(f"⚠️ Skipping response body for request {request_id} (resource not found)")
    else:
        logger.warning(f"Couldn't get response body for request {request_id}: {last_error}")
    
    return None



def capture_network_logs(driver, test_name):
    try:
        # ✅ Capture network logs
        logs = driver.get_log("performance")
        if not logs:
            logger.warning(f"❌ No network logs captured for {test_name}")
            return

        request_map = {}
        log_entries = []

        for entry in logs:
            log_data = json.loads(entry["message"])
            message = log_data.get("message", {})
            method = message.get("method", "")
            params = message.get("params", {})

            # 🔹 Capture request body
            if method == "Network.requestWillBeSent":
                request_id = params.get("requestId")
                request = params.get("request", {})
                post_data = request.get("postData")
                url = request.get("url", "")

                if post_data:
                    try:
                        request_body = json.loads(post_data)
                    except Exception:
                        request_body = post_data

                    logger.info(f"📤 Captured request body for: {url}")
                    request_map[request_id] = request_body

            # 🔹 Capture response body
            elif method == "Network.responseReceived":
                response = params.get("response", {})
                mime_type = response.get("mimeType", "")
                url = response.get("url", "")
                status_code = response.get("status", 0)
                request_id = params.get("requestId")

                if "application/json" in mime_type and request_id:
                    response_body = get_response_body(driver, request_id)
                    request_body = request_map.get(request_id, "Not captured")

                    log_entries.append({
                        "url": url,
                        "status_code": status_code,
                        "request_body": request_body,
                        "response_body": response_body or "Not captured"
                    })

        # ✅ Capture console logs
        console_logs = driver.get_log("browser")
        console_entries = []
        for log in console_logs:
            console_entries.append({
                "level": log["level"],
                "message": log["message"],
                "timestamp": log["timestamp"]
            })

        # Combine both network and console logs
        if log_entries or console_entries:
            os.makedirs("network_logs", exist_ok=True)
            log_file = f"network_logs/{test_name.replace(' ', '_')}_with_requests_and_console.json"
            
            with open(log_file, "w", encoding="utf-8") as f:
                json.dump({
                    "network_logs": log_entries,
                    "console_logs": console_entries
                }, f, indent=2, ensure_ascii=False)

            logger.info(f"✅ API request/response and console logs saved to {log_file}")
        else:
            logger.warning(f"❌ No logs captured for {test_name}")

    except Exception as e:
        logger.error(f"❌ Error capturing network logs: {e}")
def capture_logs(driver, test_name):
    """
    Capture console logs & raw network logs and save them to files.
    """
    try:
        # ✅ Console Logs
        console_logs = driver.get_log("browser")
        console_log_path = f"logs/{test_name}_console_logs.txt"
        with open(console_log_path, "w", encoding="utf-8") as file:
            for log in console_logs:
                file.write(f"[{log['level']}] {log['message']}\n")
        logger.info(f"✅ Console logs saved: {console_log_path}")

        # ✅ Raw Network Logs
        network_logs = driver.get_log("performance")
        network_log_path = f"logs/{test_name}_network_logs.json"
        with open(network_log_path, "w", encoding="utf-8") as file:
            json.dump(network_logs, file, indent=4)
        logger.info(f"✅ Raw network logs saved: {network_log_path}")

    except Exception as e:
        logger.error(f"❌ Error capturing logs: {e}")
        
class LoggedChromeDriver(webdriver.Chrome):
    def __init__(self, *args, **kwargs):
        self._test_name = self._get_test_name()
        super().__init__(*args, **kwargs)
        self.execute_cdp_cmd("Network.enable", {})  # ✅ Enable Network domain
        logger.info(f"🚀 Starting test: {self._test_name}")
        capture_logs(self, f"{self._test_name}_start")
        capture_network_logs(self,f"{self._test_name}_start")

    def _get_test_name(self):
        stack = inspect.stack()
        for frame in stack:
            if frame.function.startswith("test_"):
                return frame.function
        return "unnamed_test"
    
    def clear_network_logs(self):
        self.network_logs.clear()
        self.console_logs.clear()

    def quit(self):
        logger.info(f"🧪 Ending test: {self._test_name}")
        capture_logs(self, f"{self._test_name}_end")
        time.sleep(10)  # Give Chrome time to flush logs
        capture_network_logs(self, f"{self._test_name}_final")
        capture_logs(self, f"{self._test_name}_end")
        super().quit()


def rotate_logs():
    """
    Archives the old logs if there are more than 100 log files.
    """
    log_folder = "logs"
    archived_folder = "archived_logs"
    os.makedirs(archived_folder, exist_ok=True)

    log_files = [f for f in os.listdir(log_folder) if os.path.isfile(os.path.join(log_folder, f))]
    
    if len(log_files) > 100:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        archive_dir = os.path.join(archived_folder, f"archive_{timestamp}")
        os.makedirs(archive_dir, exist_ok=True)

        for log_file in log_files:
            shutil.move(os.path.join(log_folder, log_file), archive_dir)

        logger.info(f"✅ Archived old logs to {archive_dir}")