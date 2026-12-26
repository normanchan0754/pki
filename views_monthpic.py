# 月款式圖：依 PLAN_ERP 生產月，每廠一個區塊、每行 5 圖，不分系列
import io
import math
import os
from datetime import datetime

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse
from django.shortcuts import render
from PIL import Image, ImageDraw, ImageFont

from .models.models_base import Factory, Style_fty
from .models.models_pki01 import Plan_erp
from .myunit import get_faclist

IMG_W, IMG_H, BORD, PER_ROW, HEAD_H = 360, 480, 2, 5, 80


def _font(size):
    try:
        return ImageFont.truetype("C:\\Windows\\Fonts\\simsun.ttc", size)
    except OSError:
        return ImageFont.load_default(size)


def _newest_photo(codes, photos):
    """在 STYLE_FTY 登記的圖片及 MEDIA 下的「款號.jpg」中，取檔案修改時間最新的一張"""
    names = set()
    for code in codes:
        names |= photos.get(code.upper(), set()) | {f'{code}.jpg', f'{code}.png'}
    found = []
    for name in names:
        try:
            found.append((os.path.getmtime(os.path.join(settings.MEDIA_ROOT, name)), name))
        except OSError:
            pass
    return max(found)[1] if found else None


def get_month_style_data(faclist, month):
    """回傳 {工廠: [款式...]}，同廠同款合併，按客戶+款號排序"""
    rows = list(Plan_erp.objects.filter(planmon_text=month, ftytext_text__in=faclist).values(
        'ftytext_text', 'customer_text', 'style_text', 'ftystyle_text', 'Similar_text', 'planqty_int', 'amt_dec'))

    codes = {r['ftystyle_text'] for r in rows} | {r['style_text'] for r in rows}
    photos, similar_map = {}, {}
    for s in Style_fty.objects.filter(style_text__in=codes - {''}).values('style_text', 'Similar_text', 'photo'):
        code = s['style_text'].upper()
        if s['Similar_text']:
            similar_map[code] = s['Similar_text']
        if s['photo'] and s['photo'].lower() != 'user.jpg':
            photos.setdefault(code, set()).add(s['photo'])

    groups = {}
    for r in rows:
        style = r['style_text']
        similar = r['Similar_text'] or similar_map.get(style.upper()) or style
        item = groups.setdefault((r['ftytext_text'], r['customer_text'], similar), {
            'customer': r['customer_text'],
            'similar': similar, 'styles': set(), 'qty': 0, 'amt': 0, 'amtqty': 0, 'ftystyles': set()})
        item['ftystyles'].add(r['ftystyle_text'] or style)
        qty = r['planqty_int'] or 0
        item['styles'].add(style)
        item['qty'] += qty
        if r['amt_dec']:
            item['amt'] += r['amt_dec']
            item['amtqty'] += qty

    for item in groups.values():
        # 先用工廠款號 FTYSTYLE 找圖，找不到才用 STYLE
        item['photo'] = _newest_photo(item['ftystyles'], photos) or _newest_photo(item['styles'], photos)

    data = {}
    for (fac, _, _), item in groups.items():
        if item['qty'] > 0:
            data.setdefault(fac, []).append(item)
    for items in data.values():
        items.sort(key=lambda x: (x['customer'], min(x['styles'])))  # 客戶 + 款號
    return dict(sorted(data.items()))


def _tile(fac, item):
    try:
        image = Image.open(os.path.join(settings.MEDIA_ROOT, item['photo'])).convert('RGB')
        image = image.resize((IMG_W, IMG_H))
    except (OSError, TypeError):
        image = Image.new('RGB', (IMG_W, IMG_H), (255, 255, 0))  # 無圖：黃底
    draw = ImageDraw.Draw(image)
    big, mid, small = _font(48), _font(38), _font(24)

    draw.text((15, 24), f"{fac}  {item['customer']}", fill='black', font=big)
    draw.text((15, 336), f"({item['qty']:,})", fill='white', font=mid, stroke_width=2, stroke_fill='black')

    draw.rectangle((10, 408, IMG_W - 10, IMG_H - 5), fill='white')
    draw.text((15, 408), item['similar'], fill='black', font=big)
    styles = sorted(item['styles'])
    label = styles[0] + (f' +{len(styles) - 1}' if len(styles) > 1 else '')
    draw.text((15, 456), label, fill='black', font=small)
    if item['amtqty']:
        draw.text((IMG_W - 12, IMG_H - 10), f"{item['amt'] / item['amtqty']:.2f}",
                  fill='black', font=small, anchor='rs')
    return image


def build_month_style_pic(data, month):
    block_w = (IMG_W + BORD) * PER_ROW
    max_rows = max(math.ceil(len(v) / PER_ROW) for v in data.values())
    canvas = Image.new('RGB', (block_w * len(data) - BORD, HEAD_H + (IMG_H + BORD) * max_rows), 'black')
    draw = ImageDraw.Draw(canvas)

    for col, (fac, items) in enumerate(data.items()):
        left = block_w * col
        draw.rectangle((left, 0, left + block_w - BORD, HEAD_H - BORD), fill='white')
        total = sum(x['qty'] for x in items)
        draw.text((left + 20, 16), f'{fac}廠  {month}  {len(items)}款  {total:,}件', fill='black', font=_font(48))
        for i, item in enumerate(items):
            canvas.paste(_tile(fac, item), (left + (IMG_W + BORD) * (i % PER_ROW),
                                            HEAD_H + (IMG_H + BORD) * (i // PER_ROW)))
    for col in range(1, len(data)):  # 廠與廠之間藍線
        draw.line((block_w * col - BORD, 0, block_w * col - BORD, canvas.height), fill=(0, 0, 255), width=5)
    return canvas


@staff_member_required
def month_style_pic(request):
    pki = list(get_faclist('PKI'))
    facs = ['PKI'] + sorted(f for f in pki if f != 'PKI')
    months = list(Plan_erp.objects.filter(ftytext_text__in=pki).exclude(planmon_text='')
                  .values_list('planmon_text', flat=True).order_by('-planmon_text').distinct())

    now = datetime.now().strftime('%Y%m')
    fac = request.POST.get('fac', 'PKI')
    month = request.POST.get('month', now if now in months else (months[0] if months else ''))
    error = ''

    if request.method == 'POST':
        data = {}
        if fac in facs and month in months:
            data = get_month_style_data(pki if fac == 'PKI' else [fac], month)
        if data:
            buf = io.BytesIO()
            try:
                build_month_style_pic(data, month).save(buf, 'JPEG', quality=85)
            except (OSError, ValueError, MemoryError):
                error = '圖片太大，無法生成，請改選單一工廠。'
            else:
                response = HttpResponse(buf.getvalue(), content_type='image/jpeg')
                response['Content-Disposition'] = f'attachment; filename="style_{fac}_{month}.jpg"'
                return response
        else:
            error = '所選工廠和月份沒有排程資料。'

    return render(request, 'month_style_pic.html',
                  {'facs': facs, 'months': months, 'fac': fac, 'month': month, 'error': error})
