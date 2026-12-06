# import qrcode
import json,os,uuid
from PIL import Image, ImageDraw, ImageFont
import qrcode.constants,qrcode
from .models.models_barcode import processes  # 假設這些 Models 存在
from django.http import HttpRequest, HttpResponse, StreamingHttpResponse, JsonResponse
from django.conf import settings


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
    img = qr.make_image(fill_color=color, back_color="white").convert("RGB")  #中間的字

    # 中間超大字
    overlay_size = int(img.width * 0.18)
    overlay = Image.new("RGB", (overlay_size, overlay_size), (255,255,255)) #中間的字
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
    d.text((cx, cy), display_text, font=font, fill="black", anchor="mm")  #中間的字

    # 貼上
    pos = ((img.width - overlay_size) // 2, (img.height - overlay_size) // 2)
    img.paste(overlay, pos)

    # 底部文字
    try:
        font_small = ImageFont.truetype(FONT_CANDIDATES[0], 60)
    except:
        font_small = ImageFont.load_default()
    bottom_text = f"{TITLE} {process} TEMPLATE"

    new_h = img.height + 90
    final = Image.new("RGB", (img.width, new_h), (255,255,255))  #底端
    final.paste(img, (0, 0))
    draw_f = ImageDraw.Draw(final)
    draw_f.text((img.width // 2, img.height + 45), bottom_text, fill="black", font=font_small, anchor="mm")

    # 存檔
    # filename = f"{TITLE}_DEPTS.png"
    # final.save(filename, dpi=(300, 300))
    # print(f"成功 → {filename}  ({len(json_str)} 字元)\n")
    return final


def generate_qrcode(request):
    print(f'gen qrcode ####################################3333')
    if request.method == 'POST':
        try:
            # 1. 從 request.body 讀取原始二進位資料並轉為字典
            #json_str = json.loads(request.body)
            # 2. 像操作字典一樣獲取值
            # local_path = data.get('LOCALPATH')
            # fun_type = data.get('FUN')
            # 建議修改方式
            data_dict = json.loads(request.body)  # 先解析成 Python 物件
            MIDTEXT = data_dict.get('name')
            DESC = data_dict.get('description')
            # 重新轉回「標準雙引號」的 JSON 字串
            json_str = json.dumps(data_dict, ensure_ascii=False)

            COL = [(0, 0, 0), (143, 188, 143), (255, 255, 0)]  # 灰綠黃
            FONT_CANDIDATES = [
                r"C:\Windows\Fonts\ARIALBD.TTF",
                r"C:\Windows\Fonts\arial.ttf",
                r"C:\Windows\Fonts\msyhbd.ttc",
                r"C:\Windows\Fonts\msyh.ttc",
            ]

            # ====================== 主要迴圈 ======================

            color = COL[0]
            display_text = f"{MIDTEXT}"[:3]

            #box_size = 10,  # 調整每個小格子的像素大小， 原來是15
            # 生成 QR Code
            qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, version=None,box_size=10, border=4)
            qr.add_data(json_str)
            qr.make(fit=True)
            img = qr.make_image(fill_color=color, back_color="white").convert("RGB")  # 中間的字

            # 中間超大字
            overlay_size = int(img.width * 0.18)
            overlay = Image.new("RGB", (overlay_size, overlay_size), (255, 255, 255))  # 中間的字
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
            d.text((cx, cy), display_text, font=font, fill="black", anchor="mm")  # 中間的字

            # 貼上
            pos = ((img.width - overlay_size) // 2, (img.height - overlay_size) // 2)
            img.paste(overlay, pos)

            # 底部文字
            try:
                font_small = ImageFont.truetype(FONT_CANDIDATES[0], 60)
            except:
                font_small = ImageFont.load_default()
            bottom_text = f"{DESC}"[:20]

            new_h = img.height + 90
            final = Image.new("RGB", (img.width, new_h), (255, 255, 255))  # 底端
            final.paste(img, (0, 0))
            draw_f = ImageDraw.Draw(final)
            draw_f.text((img.width // 2, img.height + 45), bottom_text, fill="black", font=font_small, anchor="mm")

            UUID4 = '{}'.format(uuid.uuid4())[:8] + ".png"
            output_file = os.path.join(settings.TEMP_IMAGE_DIR, UUID4)  # 定义输出文件名和格式

            if final:
                # 2. 使用图像对象的 save() 方法生成文件
                try:
                    final.save(output_file)
                    print(f"✅ 图像生成成功，文件已保存到: {output_file}")
                    # (可选) 显示图像以验证效果
                    # final_image.show()
                except IOError as e:
                    print(f"❌ 保存文件时出错: {e}")

            full_url = os.path.join(settings.MEDIA_URL, output_file)  # .replace(os.path.sep, '/')
            print('#################', full_url, settings.MEDIA_URL)
            ret = ''
            ret = ret + '<img src = ' + settings.MEDIA_URL + settings.TEMP_IMAGE_DIR + UUID4 + ' class="img-fluid rounded shadow-sm" width=160 height=160 >'

            return JsonResponse(ret, safe=False)
            #return JsonResponse({'status': 'success', 'received': local_path})
        except json.JSONDecodeError:
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON'}, status=400)
    #return final


