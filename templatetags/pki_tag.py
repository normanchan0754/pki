from django import template
from django.contrib.auth.models import Group
from django.urls import reverse, NoReverseMatch
from ..models.models_daily import *

register = template.Library()



@register.filter
# 這樣就行了！Django 1.9+ 的 {% url %} 標籤已經原生支援把 dict 直接當作 keyword arguments 使用，
# 只要你把 dict「標記」成可以被展開（透過任何 filter 回傳 dict 本身即可），它就會自動展開成：
def unpack(kwargs_dict, key_order=None):
    if not isinstance(kwargs_dict, dict):
        return []

        # 1. 如果指定了顺序，则按指定顺序提取值
    if key_order and isinstance(key_order, str):
        # 允许通过逗号分隔的字符串传递顺序，例如 "fac,lt"
        keys = [k.strip() for k in key_order.split(',') if k.strip() in kwargs_dict]
        return [kwargs_dict[key] for key in keys]

        # 2. 如果没有指定顺序，则返回所有值（依赖于Python字典的插入顺序）
    return list(kwargs_dict.values())



@register.filter(name='has_group')
def has_group(user, group_name):
    try:
        group = Group.objects.get(name=group_name)
        return True if group in user.groups.all() else False
    except:
        return False
    # if group := Group.objects.filter(name=group_name).first():
    #     return group in user.groups.all()
    #
    # return False



@register.filter
def get_item(dictionary, key):
    return dictionary.get(key)

@register.filter
def split(value, delimiter):
    """Split a string by the given delimiter."""
    return value.split(delimiter) if value else []



# pki_tag.py 內容補充
# 新增這個 tag，用來取得所有唯一的 Item（跨所有日期、所有 master）

# 獲取該卡片中所有的項目名稱 (原本在 Y 軸，現在要換到 X 軸的 Header)
# @register.simple_tag
# def get_all_items(masters):
#     return dailydetail.objects.filter(master__in=masters).values_list('item', flat=True).distinct().order_by('item')

@register.simple_tag
def get_all_items(masters):
    # 關鍵：同樣依照 id 順序提取 Item 名稱
    details = dailydetail.objects.filter(master__in=masters).order_by('id')
    items = []
    for d in details:
        if d.item not in items:
            items.append(d.item)
    return items

# 獲取該日期下有多少個時段 (用於 Date 的 colspan)
@register.simple_tag
def get_period_count_for_group(masters, d):
    # 過濾出特定日期的 master，計算其對應的時段數量
    target_masters = [m for m in masters if m.datadate == d]
    return dailydetail.objects.filter(master__in=target_masters).values_list('period', flat=True).distinct().count()

# 獲取特定日期下的所有時段名稱 (用於第二層表頭)
@register.simple_tag
def get_periods_for_date(masters, d):
    target_masters = [m for m in masters if m.datadate == d]
    return dailydetail.objects.filter(master__in=target_masters).values_list('period', flat=True).distinct().order_by('period')

@register.simple_tag
def get_items_for_master(master):
    """取得該卡片主表下所有的 Item 種類"""
    return master.dailydetail.values_list('item', flat=True).distinct().order_by('item')

@register.simple_tag
def get_periods_for_master(master):
    """取得該卡片主表下所有的 Period 種類"""
    return master.dailydetail.values_list('period', flat=True).distinct().order_by('period')

@register.simple_tag
def get_detail_data(master, period, item):
    """精準取得某個單元格的數值"""
    detail = master.dailydetail.filter(period=period, item=item).first()
    return detail.data if detail else None

@register.simple_tag
def get_item_count_for_group(masters, target_date):
    """計算某一組 Master 在特定日期有多少個不重複的 Item"""
    m = next((x for x in masters if x.datadate == target_date), None)
    if not m: return 0
    return m.dailydetail.values_list('item', flat=True).distinct().count()

@register.simple_tag
def get_items_for_date(masters, target_date):
    m = next((x for x in masters if x.datadate == target_date), None)
    return m.dailydetail.values_list('item', flat=True).distinct().order_by('item') if m else []

# @register.simple_tag
# def get_all_periods(masters):
#     """取得這張卡片涉及的所有 Period"""
#     master_ids = [m.id for m in masters]
#     return dailydetail.objects.filter(master_id__in=master_ids).values_list('period', flat=True).distinct().order_by('period')
@register.simple_tag
def get_all_periods(masters):
    # 關鍵：使用 .order_by('id') 獲取明細，並用清單保留出現順序
    details = dailydetail.objects.filter(master__in=masters).order_by('id')
    periods = []
    for d in details:
        if d.period not in periods:
            periods.append(d.period)
    return periods

# @register.simple_tag
# def get_value_from_group(masters, target_date, period, item):
#     """從這組數據中，根據日期、Period、Item 撈取值"""
#     m = next((x for x in masters if x.datadate == target_date), None)
#     if m:
#         detail = m.dailydetail.filter(period=period, item=item).first()
#         return detail.data if detail else None
#     return None
@register.simple_tag
def get_value_from_group(masters, date, period, item):
    # 根據日期、時段、項目定位數值
    try:
        detail = dailydetail.objects.filter(
            master__in=masters,
            master__datadate=date,
            period=period,
            item=item
        ).first()
        return detail.data if detail else ""
    except:
        return ""

@register.simple_tag
def get_note_for_date(masters, date):
    """
    從 masters list 中找出匹配 datadate 的 master，並返回其 note。
    如果沒找到，返回空字串。
    """
    for m in masters:
        if m.datadate == date:
            return m.note if m.note else ''  # 避免 None
    return ''

# 在 pki_tag.py 中新增
@register.filter
def multiply(value, arg):
    try:
        return int(value) * int(arg)
    except (ValueError, TypeError):
        return 0
# pki_tag.py

@register.simple_tag
def get_row_total(masters, item_name):
    """
    橫向匯總：計算特定 Item 在所有日期與時段的總和
    """
    row_sum = 0
    for m in masters:
        # 使用您指定的 related_name='dailydetail'
        details = m.dailydetail.filter(item=item_name)
        for d in details:
            try:
                if d.data and d.data.strip():
                    row_sum += float(d.data)
            except (ValueError, TypeError):
                continue

    if row_sum == int(row_sum):
        return int(row_sum)
    return round(row_sum, 2)
@register.simple_tag  # 必須是 simple_tag
def get_total_for_group(masters, datadate, period):
    total = 0
    target_master = next((m for m in masters if m.datadate == datadate), None)
    if target_master:
        # 使用您模型中定義的 related_name='dailydetail'
        details = target_master.dailydetail.filter(period=period)
        for d in details:
            try:
                if d.data and d.data.strip():
                    total += float(d.data)
            except (ValueError, TypeError):
                continue
    return int(total) if total == int(total) else round(total, 2)
# @register.simple_tag
# def get_all_items_for_card(masters):
#     """取得這組資料在所有日期中出現過的所有 Item，用於統一表頭欄位"""
#     m_ids = [m.id for m in masters]
#     return dailydetail.objects.filter(master_id__in=m_ids).values_list('item', flat=True).distinct().order_by('item')
#
# @register.simple_tag
# def get_val(masters, target_date, period, item):
#     """根據日期、Period、Item 準確定位數值"""
#     # 先找到對應日期的 master
#     m = next((x for x in masters if x.datadate == target_date), None)
#     if m:
#         # 再從該 master 的相關 detail 中找值
#         d = m.dailydetail.filter(period=period, item=item).first()
#         return d.data if d else ""
#     return ""