from pathlib import Path
from pywinauto import Application
import pyautogui
import time
from pywinauto import Desktop
from pywinauto.keyboard import send_keys
from pki.services.common.utils import copy_image,copy_text
import win32gui
from datetime import datetime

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

    def _get_chat_input(self):

        groups = self.window.descendants(
            control_type="Group"
        )

        inputs = [
            element
            for element in groups
            if element.element_info.automation_id
               == "richInput"
        ]

        if len(inputs) != 1:
            raise RuntimeError(
                f"Zalo richInput expected 1, "
                f"found {len(inputs)}"
            )

        input_box = inputs[0]

        if not input_box.is_visible():
            raise RuntimeError(
                "Zalo chat input is not visible"
            )

        if not input_box.is_enabled():
            raise RuntimeError(
                "Zalo chat input is disabled"
            )

        return input_box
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

    def send_text2(self, group, message):
        self.search_group(group)
        time.sleep(2)
        copy_text(message)
        self.window.set_focus()
        send_keys("^v",with_spaces=False, vk_packet=False)
        time.sleep(3)
        send_keys("{ENTER}")
    def send_text(self,group, message):
        self.activate()
        self.search_group(group)
        time.sleep(2)
        input_box = self._get_chat_input()
        input_box.click_input()
        input_box.type_keys(
            message,
            with_spaces=True,
        )
        send_keys("{ENTER}")

    def send_image(self, group, filename):
        self.activate()
        self.search_group(group)
        time.sleep(2)
        input_box = self._get_chat_input()
        input_box.click_input()
        time.sleep(0.3)
        copy_image(filename)
        time.sleep(1)
        for i in range(3):
            try:
                input_box.click_input()
                time.sleep(0.2)
                send_keys(
                    "^v",
                    with_spaces=False,
                    vk_packet=False,
                )
                time.sleep(5)
                send_keys("{ENTER}")
                return
            except Exception as ex:
                print(
                    f"Paste Retry {i + 1}: {ex}"
                )
                self.window.set_focus()
                time.sleep(1)
                input_box = self._get_chat_input()
                input_box.click_input()
                time.sleep(0.3)
        raise RuntimeError(
            "Paste image failed"
        )
    def send_checked(self, group, message, filename):
        stamp = datetime.now().strftime("#%m%d-%H%M%S")
        self.send_txt_and_image(group, f"{message} {stamp}", filename)
        time.sleep(5)

        # 截圖存證
        self.window.capture_as_image().save(f"D:/Report/sent_{stamp[1:]}.png")

        # 編號還在輸入框 = 沒發出去
        box = self._get_chat_input()
        if any(stamp in c.window_text() for c in box.descendants()):
            raise RuntimeError(f"Zalo 訊息仍在輸入框 {stamp}")

        # 聊天畫面找不到編號 = 無法確認
        if not any(stamp in c.window_text() for c in self.window.descendants()):
            raise RuntimeError(f"Zalo 找不到已發訊息 {stamp}")

    def _ensure_front(self):
        self.window.set_focus()
        time.sleep(0.5)
        if win32gui.GetForegroundWindow() != self.window.handle:
            raise RuntimeError("Zalo 不在最前面")
    def _press(self, keys):
        self._ensure_front()
        self._get_chat_input().click_input()
        time.sleep(0.2)
        send_keys(keys, vk_packet=False)
    def send_txt_and_image(self, group,message,filename):
        self.activate()
        self.search_group(group)

        for i in range(3):
            try:
                time.sleep(2)
                copy_text(message)
                input_box = self._get_chat_input()
                input_box.click_input()
                self._press("^a{BACKSPACE}")  # 清掉上次殘留的文字
                time.sleep(0.2)
                send_keys(
                    "^v",
                    with_spaces=True,
                    vk_packet=True,
                )

                time.sleep(0.3)
                copy_image(filename)
                time.sleep(2)
                input_box = self._get_chat_input()
                input_box.click_input()
                time.sleep(0.2)

                send_keys(
                    "^v",
                    with_spaces=False,
                    vk_packet=False,
                )
                time.sleep(5)

                send_keys("{ENTER}")
                return
            except Exception as ex:
                print(
                    f"Paste Retry {i + 1}: {ex}"
                )
                self.window.set_focus()
                time.sleep(1)
                input_box = self._get_chat_input()
                input_box.click_input()
                time.sleep(0.3)
        raise RuntimeError(
            "Paste image failed"
        )

_instance = None
def get_zalo():

    global _instance

    if _instance is None:
        _instance = ZaloService()

    return _instance