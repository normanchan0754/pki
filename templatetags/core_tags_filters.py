from django import template

register = template.Library()


# used in django-filter preserve request paramters
@register.simple_tag(takes_context=True)
def param_replace(context, **kwargs):
    """
    用于URL拼接参数并去重    https://stackoverflow.com/questions/22734695/next-and-before-links-for-a-django-paginated-query/22735278#22735278
    """
    d = context['request'].GET.copy()
    for k, v in kwargs.items():
        d[k] = v
    for k in [k for k, v in d.items() if not v]:
        del d[k]
    return d.urlencode()


@register.simple_tag
def get_ieratecol(v):
    if not v:
        return "text-secondary"

    v = str(v).replace('%', '').strip()

    if v.lower() == 'nan':
        return "text-secondary"

    try:
        v = int(float(v))
    except (ValueError, TypeError):
        return "text-secondary"

    if v < 40:
        return "text-danger"
    elif v < 70:
        return "text-warning"
    else:
        return "text-white"

@register.simple_tag
def get_cmtcol(v):  #每天的產值報表，效率值
    v = int(v)
    if v<8:
        return "text-danger"
    elif v<15:
        return "text-warning"
    else:
        return "text-white"

@register.simple_tag
def color_2(value, stander):  #highline
    """Split a string by the given delimiter."""
    #print(f'###########################{value}@@@@@@@@@@@@@@@@@@@@@@2{stander}')
    v = 0 if value=='' else float(value)
    s = 0 if stander=='' else float(stander)
    if v < s:
        return "text-danger"
    else:
        return "text-primary"




from datetime import datetime, date, timedelta
@register.simple_tag
def get_datecol(v):
    """
    根據輸入日期與今日的差距返回對應的 CSS 顏色類別。

    參數:
    v: 表示日期的字符串（例如 '2025-12-01'）。
       此處假設輸入為 ISO 格式的日期字符串，您可根據實際需要修改解析方式。
    """

    # 1. 模擬「轉成日期(v)」：將輸入的字符串轉換為 date 對象
    #    您需要根據實際的輸入格式調整這行代碼。

    input_date = v

    # 2. 獲取「今天」的日期
    today = date.today()

    # 3. 計算差距：這裡的差距應該是「未來」的天數，即 value = input_date - today
    #    timedelta 對象的 .days 屬性返回天數差
    value = (input_date - today).days

    # 4. 根據差距天數返回對應的類名
    if value < 8:
        return "text-danger"
    elif value < 15:
        return "text-warning"
    else:
        return "text-white"

    # --- 示例用法 ---
    # 假設今天（運行代碼時）是某個日期
    #today_str = date.today().isoformat()


@register.filter
def analysis_value(value):
    if isinstance(value, bool):
        return value

    if isinstance(value, int):
        return f"{value:,}"

    if isinstance(value, float):
        if value.is_integer():
            return f"{int(value):,}"
        return f"{value:,.2f}".rstrip("0").rstrip(".")

    return value


@register.filter
def analysis_percent(value, key):
    key = str(key).lower()

    if "rate" in key or "percent" in key:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f"{value:g}%"

    return analysis_value(value)
