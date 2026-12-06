import time
import pyperclip

from pywinauto import Application
from pywinauto.keyboard import send_keys
# from .utils import copy_image
from pki.services.common.utils import copy_image


# def find_wechat_pid():
#     for p in psutil.process_iter(["pid", "name"]):
#
#         name = (p.info["name"] or "").lower()
#
#         if name in [n.lower() for n in WECHAT_PROCESS]:
#             return p.info["pid"]
#
#     return None
# def connect(self):
#
#     pid = find_wechat_pid()
#
#     if pid is None:
#         raise RuntimeError("WeChat is not running")
#
#     self.app = Application(backend="uia").connect(process=pid)
#     self.win = self.app.top_window()

class WechatService:
    WECHAT_PROCESS = [
        "Weixin.exe",
        "WeChat.exe",
    ]

    def __init__(self):
        self.app = None
        self.win = None
        self.connect()

    def connect(self):
        self.app = Application(backend="uia").connect(title_re=".*(微信|WeChat).*")
        # self.app = Application(backend="uia").connect(title_re=".*WeChat.*")
        self.win = self.app.top_window()

    def reconnect(self):
        self.app = None
        self.win = None
        time.sleep(1)
        self.connect()

    def activate(self):
        self.win.restore()
        self.win.set_focus()
        time.sleep(0.2)

    def open_chat(self, group):

        self.activate()

        send_keys("^f")
        time.sleep(0.3)

        send_keys("^a")
        time.sleep(0.1)

        pyperclip.copy(group)
        send_keys("^v")
        time.sleep(0.5)

        send_keys("{ENTER}")
        time.sleep(0.5)

    def _send_text(self, group, text):

        self.open_chat(group)

        pyperclip.copy(text)

        send_keys("^v")
        time.sleep(0.2)

        send_keys("{ENTER}")

    def send_text(self, group, text):

        try:
            self._send_text(group, text)

        except Exception:

            self.reconnect()

            self._send_text(group, text)

    def send_image(self, group, filename):

        self.open_chat(group)

        copy_image(filename)

        time.sleep(0.5)

        send_keys("^v")

        time.sleep(5)

        send_keys("{ENTER}")


_wechat = None


def get_wechat():
    global _wechat

    if _wechat is None:
        _wechat = WechatService()

    return _wechat
