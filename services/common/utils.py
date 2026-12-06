# utils.py

import io
from PIL import Image
from  pki.services.common.clipboard import win32clipboard


def copy_text(text):
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(str(text), win32clipboard.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()

def copy_image(filename):

    image = Image.open(filename).convert("RGB")

    output = io.BytesIO()
    image.save(output, "BMP")

    data = output.getvalue()[14:]

    output.close()

    win32clipboard.OpenClipboard()

    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(
            win32clipboard.CF_DIB,
            data
        )
    finally:
        win32clipboard.CloseClipboard()