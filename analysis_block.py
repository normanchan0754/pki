# ======================================================================
# 分析報表 prd/analysisview/  （大貨轉款 / 銷樣款數 / 產出分析）
#
# 結構：
#   json_analysis()            URL 入口：驗證參數、白名單派發、統一錯誤處理
#   json_qcocount() 等         只負責查詢資料庫
#   calc_qcocount() 等         純 pandas 計算（不碰資料庫，方便單獨測試）
# ======================================================================
import logging

logger = logging.getLogger(__name__)

# 前端維度名稱 → 欄位名稱（與 views.analysisView 共用）
ANALYSIS_DIMENSIONS = {
    '客戶': 'CSTNAME',
    '系列': 'series_text',
    '款式': 'style_type_text',
    '工廠': 'fty_text',
    '生產線': 'group_text',
    '同款': 'Similar_text',
}

# DialyFob 資料表本身有的欄位
_DIALYFOB_DIMS = ('CSTNAME', 'fty_text', 'group_text')
# DialyFob 沒有，必須從 Style_fty（款式主檔）帶入的欄位
_STYLE_DIMS = ('series_text', 'style_type_text', 'Similar_text')

_FOB_MEASURES = ['FOB', 'HOURS', 'CMT', 'QTY']


def _parse_dimensions(fieldlist):
    """'客戶,工廠' → {'客戶': 'CSTNAME', '工廠': 'fty_text'}；沒有有效維度時預設用客戶"""
    index_dict = {
        k: ANALYSIS_DIMENSIONS[k]
        for k in str(fieldlist).split(',')
        if k in ANALYSIS_DIMENSIONS
    }
    return index_dict or {'客戶': 'CSTNAME'}


def _pki_factories():
    return list(Factory.objects.filter(belong_text='PKI').values_list('name', flat=True))


def _load_style_master():
    """款式主檔：每個款號只留一筆"""
    df = pd.DataFrame.from_records(
        Style_fty.objects.all().values('style_text', 'Similar_text', 'series_text', 'style_type_text')
    )
    if df.empty:
        return pd.DataFrame(columns=['style_text', 'Similar_text', 'series_text', 'style_type_text'])
    return df.drop_duplicates(subset=['style_text'], keep='last')


def _attach_style_dims(data, styletype):
    """從款式主檔帶入 系列 / 款式 / 同款；找不到時用工廠款號、客戶碼、TBA 補上"""
    data = data.merge(styletype, left_on='ftystyle_text', right_on='style_text', how='left')
    customer = data['mpo_text'].str[1:4].replace('', 'TBA')
    data['Similar_text'] = data['Similar_text'].fillna(data['ftystyle_text'])
    data['series_text'] = data['series_text'].fillna(customer)
    data['style_type_text'] = data['style_type_text'].fillna('TBA')
    return data


def _fmt(series, dec):
    """格式化成千分位字串；空值顯示為空白（原本會顯示成 'nan'）"""
    return series.map(lambda x: '' if pd.isna(x) else format(x, f',.{dec}f'))


def _finalize(data, halfyear, index_dict, decimal_cols=None):  # noqa: index_dict 保留以便日後使用
    """統一輸出：維度改回中文、加 year 欄、千分位、欄名加 '#'（保持 JSON 欄位順序）"""
    for col, dec in (decimal_cols or {}).items():
        if col in data.columns:
            data[col] = _fmt(data[col], dec)

    # 欄位名稱改回中文（含「只選同款」時自動改用的工廠）
    data = data.rename(columns={v: k for k, v in ANALYSIS_DIMENSIONS.items()})
    data.columns = [str(c) for c in data.columns]
    data.insert(0, 'year', halfyear)
    data = build_formatters(data, 0)
    data.columns = ['#' + c for c in data.columns]

    # JSON 不允許 NaN
    data = data.astype(object).where(data.notna(), '')
    return data.to_dict('records')


# ----------------------------------------------------------------------
# 1. 大貨轉款
# ----------------------------------------------------------------------
def calc_qcocount(data, history, styletype, halfyear, vorh, index_dict):
    """
    data    : 本期大貨記錄 (mpo_text, ftystyle_text, group_text, pmon_str, prod_date, fty_text)
    history : 本期以前，每個 (group_text, ftystyle_text) 組合各一筆
    """
    if data.empty:
        return []

    data = data.merge(styletype, left_on='ftystyle_text', right_on='style_text', how='left')
    customer = data['mpo_text'].str[1:4].replace('', 'TBA')
    data['Similar_text'] = data['Similar_text'].fillna(data['ftystyle_text'])
    data['series_text'] = data['series_text'].fillna(customer)
    data['style_type_text'] = data['style_type_text'].fillna('TBA')
    data['CSTNAME'] = customer

    # 以前做過的款（pmon_str 設成 '2000' 排在最前面），用來判斷是不是「新款」
    if history is not None and not history.empty:
        history = history.merge(styletype[['style_text', 'Similar_text']],
                                left_on='ftystyle_text', right_on='style_text', how='left')
        history['Similar_text'] = history['Similar_text'].fillna(history['ftystyle_text'])
        history = history.drop_duplicates(subset=['group_text', 'Similar_text'], keep='last')
        history['pmon_str'] = '2000'
        data = pd.concat([data, history], axis=0, ignore_index=True)

    data = data.sort_values(['group_text', 'Similar_text', 'pmon_str', 'prod_date'])
    same_as_prev = (data['group_text'] == data['group_text'].shift(1)) & \
                   (data['Similar_text'] == data['Similar_text'].shift(1))
    data['newstyle'] = (~same_as_prev).astype(int)
    data = data[data['pmon_str'] > '2000'].copy()  # 移除輔助的歷史資料

    # 只選「同款」時沒有可分組的維度，改用工廠
    index = [v for v in index_dict.values() if v != 'Similar_text'] or ['fty_text']

    if vorh == 'h':
        pivot = data.groupby(index + ['pmon_str'])['Similar_text'].nunique() \
            .unstack(fill_value=0).reset_index()
        pivot.columns.name = None
        pivot.columns = [c if i < len(index) else str(c) for i, c in enumerate(pivot.columns)]
    else:
        pivot = data.groupby(index + ['pmon_str']).agg(
            款數=('Similar_text', 'nunique'), 新款數=('newstyle', 'sum')).reset_index()

    # 每個維度在整個期間內的款數合計
    for k, v in index_dict.items():
        if v in index and v in pivot.columns:
            total = data.groupby(v)['Similar_text'].nunique().rename(f'{k}款數').reset_index()
            pivot = pivot.merge(total, on=v, how='left')

    pivot = pivot.fillna(0)
    return _finalize(pivot, halfyear, index_dict)


def json_qcocount(halfyear, vorh='h', index_dict=None):
    index_dict = index_dict or {'客戶': 'CSTNAME'}
    monlist = get_month_list_from_halfyear_tag(halfyear)
    fty_list = _pki_factories()

    # 大貨 = MPO 不是以 S 結尾；篩選交給資料庫，少傳資料
    bulk = DialyFob.objects.filter(fty_text__in=fty_list).exclude(mpo_text='0').exclude(mpo_text__endswith='S')

    data = pd.DataFrame.from_records(
        bulk.filter(pmon_str__gte=monlist[0], pmon_str__lte=monlist[1]).values(
            'mpo_text', 'ftystyle_text', 'group_text', 'pmon_str', 'prod_date', 'fty_text'))

    # 歷史資料只需要「哪個班做過哪個款」，用 distinct 在資料庫去重，
    # 不再把整個歷史明細載入記憶體
    history = pd.DataFrame.from_records(
        bulk.filter(pmon_str__lt=monlist[0]).exclude(ftystyle_text='')
        .values('group_text', 'ftystyle_text').distinct())

    return calc_qcocount(data, history, _load_style_master(), halfyear, vorh, index_dict)


# ----------------------------------------------------------------------
# 2. 銷樣款數
# ----------------------------------------------------------------------
def calc_smsqcocount(data, styletype, halfyear, vorh, index_dict):
    if data.empty:
        return []

    dims = list(index_dict.values())
    if set(dims) & set(_STYLE_DIMS):
        data = _attach_style_dims(data, styletype)

    # 同一個款在期間內只算一次（保留最後出現的月份）
    data = data.drop_duplicates(subset=dims + ['ftystyle_text'], keep='last')
    counts = data.groupby(dims + ['pmon_str'])['ftystyle_text'].nunique()

    if vorh == 'h':
        result = counts.unstack(fill_value=0).reset_index()
        result.columns.name = None
    else:
        result = counts.rename('款數').reset_index()

    return _finalize(result, halfyear, index_dict)


def json_smsqcocount(halfyear, vorh='h', index_dict=None):
    index_dict = index_dict or {'客戶': 'CSTNAME'}
    monlist = get_month_list_from_halfyear_tag(halfyear)
    dims = list(index_dict.values())

    # 只查資料庫真正有的欄位；系列 / 款式 / 同款由款式主檔帶入
    # （原本直接 values('series_text') 會因 DialyFob 沒有該欄位而 500）
    native = [d for d in dict.fromkeys(dims) if d in _DIALYFOB_DIMS]
    fields = list(dict.fromkeys(native + ['mpo_text', 'ftystyle_text', 'pmon_str']))

    data = pd.DataFrame.from_records(
        DialyFob.objects.filter(fty_text__in=_pki_factories(), pmon_str__gte=monlist[0],
                                pmon_str__lte=monlist[1], mpo_text__endswith='S').values(*fields))

    return calc_smsqcocount(data, _load_style_master(), halfyear, vorh, index_dict)


# ----------------------------------------------------------------------
# 3. 產出分析
# ----------------------------------------------------------------------
def calc_analyoutput(data, styletype, halfyear, vorh, index_dict):
    if data.empty:
        return []

    dims = list(index_dict.values())
    if set(dims) & set(_STYLE_DIMS):
        data = _attach_style_dims(data, styletype)
    data[dims] = data[dims].fillna('TBA')

    data = data.rename(columns={'qty_int': 'QTY', 'hour_int': 'HOURS',
                                'fob_float': 'FOB', 'cmt_float': 'CMT'})
    decimal_cols = {}

    if vorh == 'h':
        # 橫排：每個維度一列，合計整個期間
        result = data.groupby(dims)[_FOB_MEASURES].sum().reset_index()

        qty = result['QTY'].where(result['QTY'] != 0)  # 分母為 0 → 空值，不報錯
        hrs = result['HOURS'].where(result['HOURS'] != 0)
        result['FOB/PCS'] = result['FOB'] / qty
        result['FOB/H'] = result['FOB'] / hrs
        result['CMT/PCS'] = result['CMT'] / qty
        result['CMT/H'] = result['CMT'] / hrs
        decimal_cols.update({'FOB/PCS': 2, 'FOB/H': 2, 'CMT/PCS': 2, 'CMT/H': 2})

        # 生產線工時占比與排名（在同一工廠 / 生產線內）
        group_keys = [v for v in ('fty_text', 'group_text') if v in dims]
        if 'group_text' in group_keys:
            total = result.groupby(group_keys)['HOURS'].transform('sum')
            result['GROUPHRS'] = total
            result['GHRS%'] = 100 * result['HOURS'] / total.where(total != 0)
            result = result.sort_values(group_keys + ['HOURS'],
                                        ascending=[True] * len(group_keys) + [False])
            result['SN'] = result.groupby(group_keys).cumcount() + 1
            decimal_cols['GHRS%'] = 1
    else:
        # 直排：每個維度 × 項目（FOB/HOURS/CMT/QTY）一列，月份為欄
        long = data.melt(id_vars=dims + ['pmon_str'], value_vars=_FOB_MEASURES,
                         var_name='catalog', value_name='value')
        result = long.pivot_table(index=dims + ['catalog'], columns='pmon_str',
                                  values='value', aggfunc='sum', fill_value=0).reset_index()
        result.columns.name = None

    return _finalize(result, halfyear, index_dict, decimal_cols)


def json_analyoutput(halfyear, vorh='h', index_dict=None):
    index_dict = index_dict or {'客戶': 'CSTNAME'}
    monlist = get_month_list_from_halfyear_tag(halfyear)
    dims = list(index_dict.values())

    native = [d for d in dict.fromkeys(dims) if d in _DIALYFOB_DIMS]
    fields = list(dict.fromkeys(native + [
        'mpo_text', 'ftystyle_text', 'qty_int', 'hour_int', 'fob_float', 'cmt_float', 'pmon_str']))

    data = pd.DataFrame.from_records(
        DialyFob.objects.filter(fty_text__in=_pki_factories(), pmon_str__gte=monlist[0],
                                pmon_str__lte=monlist[1]).exclude(mpo_text__endswith='S')
        .values(*fields))

    return calc_analyoutput(data, _load_style_master(), halfyear, vorh, index_dict)


# ----------------------------------------------------------------------
# URL 入口
# ----------------------------------------------------------------------
def json_analysis(request, halfyear, jsonstr, vorh='h', fieldlist='客戶'):
    # 白名單：只允許這三個報表。原本用 globals()[jsonstr] 會讓任何人
    # 透過網址呼叫本模組內（含 import 進來）的任意函式。
    reports = {
        'json_qcocount': json_qcocount,
        'json_smsqcocount': json_smsqcocount,
        'json_analyoutput': json_analyoutput,
    }
    report = reports.get(jsonstr)
    if report is None:
        return JsonResponse({'error': f'未知的報表：{jsonstr}'}, status=404)

    if vorh not in ('h', 'v'):
        vorh = 'h'

    try:
        data = report(halfyear, vorh, _parse_dimensions(fieldlist))
    except Exception as exc:
        logger.exception('json_analysis failed: %s %s %s %s', halfyear, jsonstr, vorh, fieldlist)
        return JsonResponse({'error': f'{type(exc).__name__}: {exc}'}, status=500,
                            json_dumps_params={'ensure_ascii': False})

    return JsonResponse(data, safe=False,
                        json_dumps_params={'sort_keys': False, 'ensure_ascii': False})


