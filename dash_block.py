# ======================================================================
# DASHBOARD（prd/analysisview/ 的 DASHBOARD 分頁）
# 今年半年 vs 去年同期（年份前四位 -1），逐月比較
# ======================================================================
import re

DASH_ITEMS = {'bulk': '大貨款數', 'sms': '銷樣款數', 'output': '產出分析'}
DASH_MEASURES = ['HOURS', 'WK_HOURS', 'CMT', 'QTY', 'IE', 'IE%',
                 'FOB/PCS', 'FOB/H', 'CMT/PCS', 'CMT/H']
# 各項目的顯示格式：(小數位數, 後綴)
DASH_FORMATS = {'IE%': (1, '%'), 'FOB/PCS': (2, ''), 'FOB/H': (2, ''),
                'CMT/PCS': (2, ''), 'CMT/H': (2, '')}
# 客戶篩選使用的欄位（DialyFob.CSTNAME）
_DASH_CUSTOMER_FIELD = 'CSTNAME'
_HALFYEAR_RE = re.compile(r'^\d{4}-(1st|2nd)$')


def _prev_halfyear(halfyear):
    """2026-1st → 2025-1st（只改前四位年份）"""
    year, rest = halfyear.split('-', 1)
    return f'{int(year) - 1}-{rest}'


def _split_csv(text):
    return [x for x in (text or '').split(',') if x.strip()]


def _dash_queryset(start, end, ftys, csts):
    """依工廠 / 客戶篩選；沒選 = 全部 PKI 工廠、全部客戶"""
    pki = _pki_factories()
    qs = DialyFob.objects.filter(
        fty_text__in=[f for f in ftys if f in pki] if ftys else pki,
        pmon_str__gte=start, pmon_str__lte=end)
    if csts:
        qs = qs.filter(**{f'{_DASH_CUSTOMER_FIELD}__in': csts})
    return qs


def calc_dash_series(item, data, styletype, months, measures):
    """
    回傳 {項目名稱: [每個月的數值]}，長度與 months 相同。
    沒有資料的月份：數量類為 0，比率類（分母為 0）為 None。
    """
    if item in ('bulk', 'sms'):
        name = DASH_ITEMS[item]
        if data.empty:
            return {name: [0] * len(months)}
        if item == 'bulk':
            data = data.merge(styletype[['style_text', 'Similar_text']],
                              left_on='ftystyle_text', right_on='style_text', how='left')
            data['Similar_text'] = data['Similar_text'].fillna(data['ftystyle_text'])
            counts = data.groupby('pmon_str')['Similar_text'].nunique()
        else:
            # 同一個款在期間內只算一次（保留最後出現的月份），與「銷樣款數」報表一致
            data = data.sort_values('pmon_str').drop_duplicates(subset=['ftystyle_text'], keep='last')
            counts = data.groupby('pmon_str')['ftystyle_text'].nunique()
        return {name: [int(counts.get(m, 0)) for m in months]}

    # 產出分析
    data = data.copy()
    if not data.empty:
        data['IE'] = data['wkie_float'].fillna(0) * data['qty_int'].fillna(0)
    data = data.rename(columns={'qty_int': 'QTY', 'hour_int': 'HOURS', 'fob_float': 'FOB',
                                'cmt_float': 'CMT', 'wkhour_float': 'WK_HOURS'})
    base = ['FOB', 'HOURS', 'WK_HOURS', 'CMT', 'QTY', 'IE']
    if data.empty:
        monthly = pd.DataFrame(0.0, index=months, columns=base)
    else:
        monthly = data.groupby('pmon_str')[base].sum().reindex(months, fill_value=0)

    def ratio(num, den):
        den = monthly[den].where(monthly[den] != 0)
        return monthly[num] / den

    series = {c: monthly[c] for c in base}
    series['IE%'] = 100 * ratio('IE', 'WK_HOURS')
    series['FOB/PCS'] = ratio('FOB', 'QTY')
    series['FOB/H'] = ratio('FOB', 'HOURS')
    series['CMT/PCS'] = ratio('CMT', 'QTY')
    series['CMT/H'] = ratio('CMT', 'HOURS')

    return {m: [None if pd.isna(v) else float(v) for v in series[m]] for m in measures}


def dash_compare(name, cur, prev):
    """加上「今年 - 去年」和「今年 ÷ 去年 × 100」兩列（任一方沒有值或去年為 0 → None）"""
    diff = [c - p if c is not None and p is not None else None for c, p in zip(cur, prev)]
    pct = [c / p * 100 if c is not None and p not in (None, 0) else None for c, p in zip(cur, prev)]
    dec, suffix = DASH_FORMATS.get(name, (0, ''))
    return {'name': name, 'decimals': dec, 'suffix': suffix,
            'cur': cur, 'prev': prev, 'diff': diff, 'pct': pct}


def _dash_load(item, halfyear, ftys, csts):
    """查詢某個半年的原始資料，並回傳 (月份列表, DataFrame)"""
    months, start, end = _month_range(halfyear)
    qs = _dash_queryset(start, end, ftys, csts)
    if item == 'bulk':
        qs = qs.exclude(mpo_text='0').exclude(mpo_text__endswith='S')
        fields = ['ftystyle_text', 'pmon_str']
    elif item == 'sms':
        qs = qs.filter(mpo_text__endswith='S')
        fields = ['ftystyle_text', 'pmon_str']
    else:
        qs = qs.exclude(mpo_text__endswith='S')
        fields = ['qty_int', 'hour_int', 'fob_float', 'cmt_float', 'wkie_float', 'wkhour_float', 'pmon_str']
    return months, pd.DataFrame.from_records(qs.values(*fields))


def json_dashboard(request, halfyear=None):
    """GET ?halfyear=2026-1st&item=output&fty=A,B&cst=X,Y&measures=HOURS,IE"""
    halfyear = request.GET.get('halfyear', '')
    item = request.GET.get('item', '')
    if not _HALFYEAR_RE.match(halfyear):
        return JsonResponse({'error': f'年份格式錯誤：{halfyear}'}, status=400)
    if item not in DASH_ITEMS:
        return JsonResponse({'error': f'未知的項目：{item}'}, status=400)

    ftys = _split_csv(request.GET.get('fty'))
    csts = _split_csv(request.GET.get('cst'))
    measures = [m for m in _split_csv(request.GET.get('measures')) if m in DASH_MEASURES] or DASH_MEASURES
    measures = [m for m in DASH_MEASURES if m in measures]   # 固定順序

    prev = _prev_halfyear(halfyear)
    try:
        styletype = _load_style_master() if item == 'bulk' else None
        cur_months, cur_data = _dash_load(item, halfyear, ftys, csts)
        prev_months, prev_data = _dash_load(item, prev, ftys, csts)
        cur_series = calc_dash_series(item, cur_data, styletype, cur_months, measures)
        prev_series = calc_dash_series(item, prev_data, styletype, prev_months, measures)
    except Exception as exc:
        logger.exception('json_dashboard failed: %s %s', halfyear, item)
        return JsonResponse({'error': f'{type(exc).__name__}: {exc}'}, status=500,
                            json_dumps_params={'ensure_ascii': False})

    return JsonResponse({
        'title': f'{halfyear} vs {prev}',
        'cur_year': halfyear[:4], 'prev_year': prev[:4],
        'months': [m[-2:] for m in cur_months],          # 前端顯示 #04 … #09
        'item': DASH_ITEMS[item],
        'sections': [dash_compare(n, cur_series[n], prev_series[n]) for n in cur_series],
    }, json_dumps_params={'ensure_ascii': False})


def json_dashboard_options(request):
    """GET ?halfyear=2026-1st → 工廠、客戶的可選清單（客戶為該年與去年同期出現過的）"""
    halfyear = request.GET.get('halfyear', '')
    if not _HALFYEAR_RE.match(halfyear):
        return JsonResponse({'error': f'年份格式錯誤：{halfyear}'}, status=400)

    ftys = _pki_factories()
    start = _month_range(_prev_halfyear(halfyear))[1]
    end = _month_range(halfyear)[2]
    csts = (DialyFob.objects.filter(fty_text__in=ftys, pmon_str__gte=start, pmon_str__lte=end)
            .exclude(**{_DASH_CUSTOMER_FIELD: ''}).values_list(_DASH_CUSTOMER_FIELD, flat=True)
            .distinct().order_by(_DASH_CUSTOMER_FIELD))
    return JsonResponse({'factories': sorted(ftys), 'customers': [c for c in csts if c],
                         'measures': DASH_MEASURES},
                        json_dumps_params={'ensure_ascii': False})


