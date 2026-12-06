# import qrcode
import json
from PIL import Image, ImageDraw, ImageFont
import qrcode.constants
from .models.models_barcode import *  # 假設這些 Models 存在


def generate_qrcode_kc(TITLE, process, GROUP):
    FAC = ['A']  # 廠區
    COL = [(0, 0, 0), (143, 188, 143), (255, 255, 0)]  # 灰綠黃
    ALL = ['PKI', ]  # 公司
    isinstance = processes.objects.get(process=process)
    # GROUP = ['DC-DI','DC-VE','KT-DI','KT-VE']
    # 所有廠都一樣的共用設定
    COMMON_DETAILS = [
        {"id": 4, "title": "SERVER", "details": isinstance.serverUrl},
        {"id": 5, "title": "apiSecretKey", "details": isinstance.apikey},
        {"id": 6, "title": "scantype", "details": isinstance.scanType},
        {"id": 7, "title": "specialChar", "details": isinstance.specialChar},
        {"id": 8, "title": "splitChar", "details": isinstance.splitChar},
        {"id": 9, "title": "Key Position", "details": isinstance.keyPos},
        {"id": 10, "title": "QTY Position", "details": isinstance.qtyPos},
        {"id": 11, "title": "Info", "details": isinstance.info},
        {"id": 12, "title": "Process", "details": isinstance.process},
        {"id": 13, "title": "Delete duplicates", "details": str(isinstance.deleteduplicates).lower()}
    ]

    FONT_CANDIDATES = [
        r"C:\Windows\Fonts\ARIALBD.TTF",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
    ]

    # ====================== 主要迴圈 ======================

    color = COL[0]

    # 產生該廠專屬部門代碼：A01~A10, B01~B10, C01~C10
    # depts = [f"{factory}{i:02d}" for i in range(1, 11)]
    depts = [f"{g}" for g in GROUP]

    print(f"dept:{depts}")
    # 組合該廠專屬 JSON
    config = {
        "depts": depts,
        "common": COMMON_DETAILS
    }
    json_str = json.dumps(config, separators=(',', ':'), ensure_ascii=False)

    display_text = f"{TITLE}"

    # 生成 QR Code
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=15, border=4)
    qr.add_data(json_str)
    qr.make(fit=True)
    img = qr.make_image(fill_color=color, back_color="white").convert("RGB")

    # 中間超大字
    overlay_size = int(img.width * 0.18)
    overlay = Image.new("RGB", (overlay_size, overlay_size), color)
    d = ImageDraw.Draw(overlay)

    # 載入最大字型
    font_size = 120
    font = ImageFont.load_default()
    for path in FONT_CANDIDATES:
        try:
            font = ImageFont.truetype(path, font_size)
            break
        except:
            pass

    # 自動縮放字體
    while True:
        bbox = d.textbbox((0, 0), display_text, font=font)
        if bbox[2] - bbox[0] <= overlay_size * 0.92 and bbox[3] - bbox[1] <= overlay_size * 0.92:
            break
        font_size -= 10
        if font_size < 100:
            break
        try:
            font = ImageFont.truetype(FONT_CANDIDATES[0], font_size)
        except:
            break

    # 白色描邊（8方向）→ 超立體
    cx = overlay_size // 2
    cy = overlay_size // 2
    offsets = [(-4, -4), (-4, 4), (4, -4), (4, 4), (-4, 0), (4, 0), (0, -4), (0, 4)]
    for dx, dy in offsets:
        d.text((cx + dx, cy + dy), display_text, font=font, fill="white", anchor="mm")
    # 主字：黑色
    d.text((cx, cy), display_text, font=font, fill="black", anchor="mm")

    # 貼上
    pos = ((img.width - overlay_size) // 2, (img.height - overlay_size) // 2)
    img.paste(overlay, pos)

    # 底部文字
    try:
        font_small = ImageFont.truetype(FONT_CANDIDATES[0], 40)
    except:
        font_small = ImageFont.load_default()
    bottom_text = f"{TITLE} QRCODE TEMPLATE"

    new_h = img.height + 90
    final = Image.new("RGB", (img.width, new_h), color)
    final.paste(img, (0, 0))
    draw_f = ImageDraw.Draw(final)
    draw_f.text((img.width // 2, img.height + 45), bottom_text, fill="black", font=font_small, anchor="mm")

    # 存檔
    filename = f"{TITLE}_DEPTS.png"
    final.save(filename, dpi=(300, 300))
    print(f"成功 → {filename}  ({len(json_str)} 字元)\n")
    return filename

def get_qrcode_kc(text, process):
    FAC = ['A']  # 廠區
    COL = [(169, 169, 169), (143, 188, 143), (255, 255, 0)]  # 灰綠黃
    ALL = ['PKI', ]  # 公司
    # GROUP = ['01','02','03','04','05','06','07','08','09','10','11','12','13','14','15','16','17','18']
    GROUP = ['A01', 'A02', 'A03', 'A04', 'A05', 'A06', 'A07', 'A08', 'A09', 'A10', 'A11', 'A12', 'A13', 'A14', 'A15',
             'A16', 'A17', 'A18']
    # GROUP = ['DC-DI','DC-VE','KT-DI','KT-VE']
    # 所有廠都一樣的共用設定
    COMMON_DETAILS = [
        {"id": 4, "title": "SERVER", "details": "https://pkiqrcode-one.vercel.app/api/upload"},
        {"id": 5, "title": "apiSecretKey", "details": "mU0BlViWnUea0ZxxBDP7izWP4fEv7V1uvfiiMGPSqng"},
        {"id": 6, "title": "scantype", "details": "qrCode"},
        {"id": 7, "title": "specialChar", "details": "@"},
        {"id": 8, "title": "splitChar", "details": "|"},
        {"id": 9, "title": "Key Position", "details": "2"},
        {"id": 10, "title": "QTY Position", "details": "8"},
        {"id": 11, "title": "Info", "details": "3,6,9"},
        {"id": 12, "title": "Process", "details": "KC"},
        {"id": 13, "title": "Delete duplicates", "details": "true"}
    ]

    FONT_CANDIDATES = [
        r"C:\Windows\Fonts\ARIALBD.TTF",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
    ]

    print("開始產生「一廠一碼」QR Code（A01~A10 / B01~B10 / C01~C10）\n")

    # ====================== 主要迴圈 ======================
    for company in ALL:
        for idx, factory in enumerate(FAC):
            color = COL[idx]

            # 產生該廠專屬部門代碼：A01~A10, B01~B10, C01~C10
            # depts = [f"{factory}{i:02d}" for i in range(1, 11)]
            depts = [f"{g}" for g in GROUP]

            print(f"dept:{depts}")
            # 組合該廠專屬 JSON
            config = {
                "depts": depts,
                "common": COMMON_DETAILS
            }
            json_str = json.dumps(config, separators=(',', ':'), ensure_ascii=False)

            display_text = f"{company} {factory}"

            print(f"產生 → {company}_{factory}_DEPTS.png  ({', '.join(depts)})")

            # 生成 QR Code
            qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=15, border=4)
            qr.add_data(json_str)
            qr.make(fit=True)
            img = qr.make_image(fill_color=color, back_color="white").convert("RGB")

            # 中間超大字
            overlay_size = int(img.width * 0.18)
            overlay = Image.new("RGB", (overlay_size, overlay_size), color)
            d = ImageDraw.Draw(overlay)

            # 載入最大字型
            font_size = 120
            font = ImageFont.load_default()
            for path in FONT_CANDIDATES:
                try:
                    font = ImageFont.truetype(path, font_size)
                    break
                except:
                    pass

            # 自動縮放字體
            while True:
                bbox = d.textbbox((0, 0), display_text, font=font)
                if bbox[2] - bbox[0] <= overlay_size * 0.92 and bbox[3] - bbox[1] <= overlay_size * 0.92:
                    break
                font_size -= 10
                if font_size < 100:
                    break
                try:
                    font = ImageFont.truetype(FONT_CANDIDATES[0], font_size)
                except:
                    break

            # 白色描邊（8方向）→ 超立體
            cx = overlay_size // 2
            cy = overlay_size // 2
            offsets = [(-4, -4), (-4, 4), (4, -4), (4, 4), (-4, 0), (4, 0), (0, -4), (0, 4)]
            for dx, dy in offsets:
                d.text((cx + dx, cy + dy), display_text, font=font, fill="white", anchor="mm")
            # 主字：黑色
            d.text((cx, cy), display_text, font=font, fill="black", anchor="mm")

            # 貼上
            pos = ((img.width - overlay_size) // 2, (img.height - overlay_size) // 2)
            img.paste(overlay, pos)

            # 底部文字
            try:
                font_small = ImageFont.truetype(FONT_CANDIDATES[0], 40)
            except:
                font_small = ImageFont.load_default()
            bottom_text = f"{company} {factory}廠專用設定（{factory}01 ~ {factory}10）"

            new_h = img.height + 90
            final = Image.new("RGB", (img.width, new_h), color)
            final.paste(img, (0, 0))
            draw_f = ImageDraw.Draw(final)
            draw_f.text((img.width // 2, img.height + 45), bottom_text, fill="black", font=font_small, anchor="mm")

            # 存檔
            filename = f"{company}_{factory}_DEPTS.png"
            final.save(filename, dpi=(300, 300))
            print(f"成功 → {filename}  ({len(json_str)} 字元)\n")
