"""Drive the web interface in a real browser. Needs selenium and Chromium.

Usage: check_web.py SCREENSHOT_FOLDER. Everything but the browser is simulated.
"""

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from fakes import controller, executable
from remote_debugger.config import Config
from remote_debugger.settings import Settings
from remote_debugger.ui.status import GDBState
from remote_debugger.web import WebInterface
from test_openocd import free_port


class Browser:
    def __init__(self, port, shots):
        options = webdriver.ChromeOptions()
        for option in ("--headless=new", "--no-sandbox", "--window-size=1000,1150"):
            options.add_argument(option)
        self.driver = webdriver.Chrome(options=options)
        self.base = f"http://localhost:{port}"
        self.shots = shots

    def wait(self, condition, what):
        WebDriverWait(self.driver, 15, 0.1).until(lambda _: condition(), what)
        print("ok  ", what, flush=True)

    def text(self):
        return self.driver.find_element(By.TAG_NAME, "body").text

    def sees(self, text):
        self.wait(lambda: text.lower() in self.text().lower(), f"shows {text!r}")

    def open(self, path):
        self.driver.get(self.base + path)
        self.wait(lambda: self.driver.execute_script("return window.socket?.connected === true"),
                  f"{path} is live")

    def click(self, label, scope="//body"):
        """Click the last match: a dialog comes after the page that opened it."""
        path = f"{scope}//*[self::button or @role='option'][normalize-space()='{label}' or .//*[normalize-space()='{label}']]"

        def press():
            found = [item for item in self.driver.find_elements(By.XPATH, path) if item.is_displayed()]
            if not found:
                return False
            try:
                found[-1].click()
                return True
            except Exception:  # Still covered by a closing dialog.
                return False

        self.wait(press, f"click {label!r}")

    def select(self, label, option):
        self.driver.find_element(By.XPATH, f"//label[.//*[text()='{label}']]").click()
        self.click(option)

    def shot(self, name):
        self.driver.save_screenshot(str(self.shots / f"{name}.png"))


def main():
    shots = Path(sys.argv[1])
    shots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as name:
        folder = Path(name)
        config = Config(gdb_port=free_port(), web_port=free_port())
        app = controller(Settings(), folder=folder, config=config, executable=executable(folder, FAKE_DELAY="0.5"),
                         web=WebInterface(config.web_port))
        app.start()
        while app.state.task:
            pass
        app.enable_web().result(120)
        browser = Browser(config.web_port, shots)
        try:
            browser.open("/debugger")
            browser.click("Start GDB server")
            browser.sees("Select a probe first")
            browser.select("Probe", "ST-Link")
            browser.wait(lambda: app.state.settings.probe == "st-link", "probe is saved")
            browser.select("Target", "STM32F4")
            browser.wait(lambda: app.state.settings.profile == "stm32f4x", "target is saved")
            field = browser.driver.find_element(By.XPATH, "//input[@type='number']")
            browser.driver.execute_script("arguments[0].scrollIntoView({block: 'center'})", field)
            field.send_keys("480\n")
            browser.wait(lambda: app.state.settings.speed_khz == 480, "speed is saved")
            browser.click("Start GDB server")
            browser.sees("waiting for GDB")
            browser.shot("debugger")
            app.stop_server().result(10)  # As if changed on the LCD.
            app.change(profile="stm32l0")
            browser.sees("Start GDB server")
            browser.sees("STM32L0")
            app.change(profile="stm32f4x")

            browser.open("/flash")
            source = folder / "blinky.bin"
            source.write_bytes(os.urandom(300_000))
            upload = browser.driver.find_element(By.XPATH, "//input[@type='file']")
            upload.send_keys(str(source))
            browser.sees("Uploaded blinky.bin")
            browser.wait(lambda: (folder / "uploads/blinky.bin").read_bytes() == source.read_bytes(), "upload is intact")
            browser.driver.find_element(By.XPATH, "//input[@type='file']").send_keys(str(source))
            browser.sees("already exists")
            browser.click("Replace")
            browser.click("Flash")
            browser.sees("to STM32F4 at 0x08000000")
            browser.shot("flash-confirm")
            browser.click("Flash", "//*[contains(@class,'q-dialog')]")
            browser.sees("Flashed and verified")
            browser.shot("flash")
            browser.click("Delete")
            browser.click("Delete", "//*[contains(@class,'q-dialog')]")
            browser.sees("Deleted blinky.bin")

            browser.open("/network")
            browser.click("Scan networks")
            browser.click("Laboratory 2.4 GHz north wing")
            browser.sees("Password for Laboratory")
            browser.driver.find_element(By.XPATH, "//input[@type='password']").send_keys("password1\n")
            browser.sees("cuts your own connection")
            browser.click("Connect", "//*[contains(@class,'q-dialog')]")
            browser.sees("Connected to Laboratory")
            browser.click("Show known networks")
            browser.sees("Workshop")
            browser.shot("network")
            browser.click("Show password")
            browser.sees(app.ap_password().result(10))
            browser.click("Close")

            browser.open("/device")
            browser.click("Read diagnostics")
            browser.sees("Free memory")
            browser.shot("device")
            browser.open("/")
            browser.sees("Access point" if app.state.network.mode == "ap" else "Wi-Fi")
            browser.shot("status")
            browser.open("/device")
            browser.click("Disable")
            browser.click("Disable", "//*[contains(@class,'q-dialog')]")
            browser.wait(lambda: not app.state.web_running, "web interface disables itself")
            assert app.state.gdb is GDBState.STOPPED
        except BaseException:
            browser.shot("failure")
            print(browser.text())
            raise
        finally:
            browser.driver.quit()
            app.close()
    print("All web checks passed")


if __name__ == "__main__":
    main()
