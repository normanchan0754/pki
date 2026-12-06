from pathlib import Path
from pywinauto import Application
import pyautogui
import time
from pywinauto import Desktop
from pywinauto.keyboard import send_keys
from pki.services.common.utils import copy_image

class ZaloService:

    def __init__(self):
        self.window = None

    def connect(self):

        desktop = Desktop(backend="uia")

        self.window = desktop.window(title="Zalo")

        self.window.wait("ready", timeout=10)

    def activate(self):
        self.connect()
        self.window.set_focus()
        time.sleep(0.2)

    def dump_controls(self):

        print("=" * 80)

        for c in self.window.descendants():
            try:
                print(
                    f"{c.friendly_class_name():15}",
                    f"{c.element_info.control_type:12}",
                    repr(c.window_text()),
                    c.element_info.automation_id
                )
            except Exception:
                pass

        print("=" * 80)
    def get_search_edit(self):

        edits = self.window.descendants(control_type="Edit")
        print("========== FIND EDIT ==========")
        for i, e in enumerate(edits):
            print(
                i,
                repr(e.window_text()),
                e.element_info.automation_id,
                e.rectangle()
            )
        print("==========================")

        return edits[0]

    def get_chat_edit(self):
        edits = self.window.descendants(control_type="Edit")
        if len(edits) < 2:
            raise RuntimeError("Chat Edit not found")
        return edits[-1]

    def get_message_edit(self):
        edits = self.window.descendants(control_type="Edit")
        return max(
            edits,
            key=lambda e: e.rectangle().top
        )
    def search_group(self, group):
        self.activate()
        edit = self.get_search_edit()
        edit.set_focus()
        edit.type_keys("^a{BACKSPACE}")
        time.sleep(0.2)
        edit.type_keys(group, with_spaces=True)
        time.sleep(0.8)
        edit.type_keys("{ENTER}")

    def send_text(self, group, message):
        self.search_group(group)
        time.sleep(1)
        send_keys(message, with_spaces=True, vk_packet=True)
        time.sleep(1)
        send_keys("{ENTER}")

    def send_image(self, group, filename):
        copy_image(filename)
        self.search_group(group)
        time.sleep(0.5)
        self.window.set_focus()
        # Paste（最多重试3次）
        for i in range(3):
            try:
                send_keys("^v", vk_packet=False)
                time.sleep(2)
                send_keys("{ENTER}")
                return
            except Exception as ex:
                print(f"Paste Retry {i + 1}: {ex}")
                self.window.set_focus()
                time.sleep(1)

        raise RuntimeError("Paste image failed")

_instance = None


def get_zalo():

    global _instance

    if _instance is None:
        _instance = ZaloService()

    return _instance