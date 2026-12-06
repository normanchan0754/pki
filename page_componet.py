from .models.models_base import Basedata,Factory,Customer
# from .models.models_pki01 import *
from django.core.cache import cache

def get_fac_choice(initial='ALL'):
    # # 1. 先試著從快取（記憶體）裡拿已經組裝好的 options
    options = cache.get('global_factory_options')

    if not options:
        options = [{"value": "ALL", "text": ""}]
        # 2. 💡 從資料庫查詢目前所有啟用的工廠 (建議只選取需要的欄位，效能較好)
        # 假設 Model 欄位是 factory_code 和 factory_name
        fac_queryset = Factory.objects.filter(used_bool=True).values('name', 'belong_text')
        # 3. 動態組裝成前端認得的格式
        for fac in fac_queryset:
            options.append({
                "value": fac['name'],
                "text": fac['name']
            })
        # 3. 💡 把結果存入快取，保存 24 小時 (86400 秒)
        cache.set('global_factory_options', options, 86400)
    else:
        print("====== ⚡ 成功命中快取，無須讀取資料庫 ======")

    return {
        "id": "fac_choice",
        "label": "FAC",
        "type": "select",
        "options": options,
        "initial": initial
    }


def get_pkiabc_choice(initial='ALL'):  # PKI 三個廠
    return {
        "id": "fac_choice",
        "label": "FAC",
        "type": "select",
        "options": [
            {"value": "ALL", "text": ""},
            {"value": "A", "text": "A"},
            {"value": "B", "text": "B"},
            {"value": "C", "text": "C"}
        ],
        "initial": initial
    }


def get_cst_choice(initial='ALL'):
    options = [{"value": "ALL", "text": ""}]
    # 💡 寫法二：直接用 queryset 跑迴圈 (等同於上面的做法)
    cst_queryset = Customer.objects.filter(used_bool=True)
    for cst in cst_queryset:
        options.append({
            "value": str(cst.name),  # 確保 value 是字串
            "text": cst.name  # 顯示名稱
        })

    return {
        "id": "cst_choice",
        "label": "CST",
        "type": "select",
        "options": options,
        "initial": initial
    }

def get_halfyear_choice(initial=None):
    options = []
    # 💡 寫法二：直接用 queryset 跑迴圈 (等同於上面的做法)
    halfyear_queryset = Basedata.objects.filter(
        used_bool=True,
        myname='HALFYEAR'
    ).order_by('-used_bool', '-mydesc').values('myname', 'mydesc')
    for hy in halfyear_queryset:
        options.append({
            "value": str(hy['mydesc']),
            "text": str(hy['mydesc']),
        })
    if (initial=='LAST') or  (initial is None) and len(options) > 0:
        final_initial = options[0]["value"]
    else:
        final_initial = initial  # 如果有傳入特定值（例如 initial='5'），就用傳入的值

    return {
        "id": "hy_choice",
        "label": "HALFYEAR",
        "type": "select",
        "options": options,
        "initial": final_initial
    }


# 日期等不需要 Model 的組件維持原樣
def get_date_range(start_id="start_date", end_id="end_date", label="日期區間"):
    return {
        "id": "date_range_group",
        "label": label,
        "type": "date_range",
        "start_id": start_id,
        "end_id": end_id
    }