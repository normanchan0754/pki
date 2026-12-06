from .models.models_pki01 import Plan_erp,Fcs_Dialy,Fcs_Dialy_APS,Holiday,Material_set
from django.conf import settings
import json
import pandas as pd
from django.shortcuts import render
from datetime import date, timedelta
from django.db.models import F
from django.http import JsonResponse
from .myunit import get_style_photo_maps
def production_timeline(request):
    is_ajax = (request.headers.get('X-Requested-With') == 'XMLHttpRequest')

    today = date.today()

    # =========================================
    # 預設月份 = 下一個月
    # 例如現在 2026/08 → 預設 2026/09
    # =========================================
    if today.month == 12:
        default_year = today.year + 1
        default_month = 1
    else:
        default_year = today.year
        default_month = today.month  # + 1

    # =========================================
    # 查詢範圍
    # =========================================
    today = date.today()

    # =========================================
    # 前端傳入月份
    #
    # ?month=2026-09
    #
    # 沒有傳 → 當前月
    # =========================================
    start_value = request.GET.get('start')
    period = request.GET.get('period', '1')
    source = request.GET.get('source', 'erp')
    print(f'period = {period}')
    try:
        period = int(period)
    except (ValueError, TypeError):
        period = 1

    if period not in (1, 3, 6):
        period = 1

    if start_value:
        try:
            year, month = map(int, start_value.split('-'))
            date_from = date(year, month, 1)
        except (ValueError, TypeError):
            date_from = date(today.year, today.month, 1)
    else:
        date_from = date(today.year, today.month, 1)

    # 期間結束月
    if date_from.month + period > 12:
        date_to = date(date_from.year + (date_from.month + period - 1) // 12,
                       (date_from.month + period - 1) % 12 + 1, 1)
    else:
        date_to = date(date_from.year, date_from.month + period, 1)

    # 保留原本「月份結束後 + 10 天」的貨期資料
    query_date_to = (date_to + timedelta(days=10) - timedelta(days=1))

    print(date_from,date_to,'from to ======================================')

    # 就是換了個來源
    if source == 'erp':
        # ERP 小排程
        df = pd.DataFrame.from_records(
            Plan_erp.objects.filter(ftyarea_text='PKI', plandate_date__gte=date_from,
                plandate_date__lte=query_date_to,).annotate(
                prod_date=F('plandate_date'), pocrd_date=F('plancrd_date'),
                qty_int=F('planqty_int'), ).values('ftytext_text', 'group_text', 'Similar_text',
                                                   'prod_date', 'pocrd_date', 'qty_int',
                                                   'customer_text', 'buy_text', 'mpo_text',
                                                   'season_text', ))

        df_Material_set = pd.DataFrame.from_records(
            Material_set.objects.all().values())
        df_Material_set['FMaterial_date'] = pd.to_datetime(df_Material_set['FMaterial_date'], errors='coerce')
        df = pd.merge(df, df_Material_set[['mpo_text', 'FMaterial_date']], on=['mpo_text'], how='left')
    else:
        # 中排程
        df = pd.DataFrame.from_records(
            Fcs_Dialy.objects.filter(prod_date__gte=date_from, prod_date__lte=query_date_to,).annotate(ftytext_text=F('fty_text'),).values('ftytext_text', 'group_text', 'Similar_text',
                                                     'prod_date', 'pocrd_date', 'qty_int',
                                                     'customer_text', 'buy_text', 'mpo_text',
                                                     'season_text', ))

    # =========================================
    # 空資料處理
    # =========================================

    df.rename(columns={"Similar_text": "style_text"}, inplace=True)

    if df.empty:
        print('==============empty====================')

        timeline_data = []
        factory_groups = {}

        if is_ajax:
            return JsonResponse(
                {'timeline_data': timeline_data, 'factory_groups': factory_groups, })

        context = {'timeline_data': json.dumps(timeline_data, ensure_ascii=False),
            'timeline_styles': json.dumps([], ensure_ascii=False),
            'factory_groups': json.dumps(factory_groups, ensure_ascii=False),
            'default_year': default_year, 'default_month': default_month,
            'factory_list': ['A01', 'A02', 'A03'], }

        return render(request, 'plan\\production_timeline.html', context)

    # =========================================
    # 資料整理
    # =========================================
    df.loc[df['mpo_text'].fillna('').astype(str).str.endswith('S'), 'style_text'] = 'SMS'
    df['prod_date'] = pd.to_datetime(df['prod_date'], errors='coerce')
    df['pocrd_date'] = pd.to_datetime(df['pocrd_date'], errors='coerce')
    df['qty_int'] = pd.to_numeric(df['qty_int'], errors='coerce').fillna(0)
    # =========================================
    # Daily Matrix
    # =========================================
    daily_matrix = []

    # =========================================
    # Daily Matrix：日期 + 班組 + 款號 SUM
    # =========================================
    daily_df = (
        df.groupby(['prod_date', 'group_text', 'style_text'], as_index=False, sort=True).agg(
            quantity=('qty_int', 'sum'), planned_quantity=('qty_int', 'sum'),
            factory=('ftytext_text', 'first'), ))

    daily_matrix = [{'factory': str(row['factory'] or ''), 'group': str(row['group_text'] or ''),
        'style': str(row['style_text'] or ''), 'date': row['prod_date'].strftime('%Y-%m-%d'),
        'quantity': float(row['quantity']), 'planned_quantity': float(row['planned_quantity']), }
        for _, row in daily_df.iterrows()]
     # =========================================
    # 去除沒有 GROUP、STYLE 或生產日期
    # =========================================
    df = df.dropna(subset=['group_text', 'style_text', 'prod_date', ]).copy()
    # =========================================
    # 依 GROUP + 生產日期排序
    # =========================================
    df = df.sort_values(['group_text', 'prod_date', ]).reset_index(drop=True)
    # =========================================
    # 找「連續生產區段」
    #
    # GROUP + STYLE 都相同
    # 才算同一段
    #
    # A01 A
    # A01 A
    # A01 B
    # A01 B
    # A01 A
    #
    # →
    # A01 A 第1段
    # A01 B 第1段
    # A01 A 第2段
    # =========================================
    df['_prev_group'] = (df['group_text'].shift(1))
    df['_prev_style'] = (df['style_text'].shift(1))
    df['_new_segment'] = ((df['group_text'] != df['_prev_group']) | (df['style_text'] != df['_prev_style'])).astype(int)
    df['_segment'] = (df['_new_segment'].cumsum())
    style_map, similar_map = get_style_photo_maps()

    df['photo'] = (df['style_text'].map(style_map)) #.map(similar_map))
    # =========================================
    # 每一個連續生產區段
    # =========================================
    styles = (df[['group_text', 'style_text', ]].drop_duplicates().values.tolist())

    segments = (df.groupby(['ftytext_text', 'group_text', 'style_text', '_segment', ], sort=False).agg(
        start=('prod_date', 'min',), end=('prod_date', 'max',), quantity=('qty_int', 'sum',), maxqty_day=('qty_int', 'max',),minqty_day=('qty_int', 'min',),  # 同一段取最新貨期
        delivery=('pocrd_date', 'max',),FMaterial_date=('FMaterial_date', 'min',), customer=('customer_text', 'first',), buy=('buy_text', 'first',),
        season=('season_text', 'first',),photo = ('photo', 'first'), ).reset_index())
    #
    # 每個生產區段保留所有貨期 + 對應數量
    delivery_details = {}

    for segment_key, group_df in df.groupby(
            ['ftytext_text', 'group_text', 'style_text', '_segment'], sort=False):
        detail_df = (group_df.dropna(subset=['pocrd_date']).groupby('pocrd_date', as_index=False)[
            'qty_int'].sum().sort_values('pocrd_date'))

        delivery_details[segment_key] = [{'delivery': row['pocrd_date'].strftime('%Y-%m-%d'),
            'quantity': float(row['qty_int']), } for _, row in detail_df.iterrows()]
    # =========================================
    # Y 軸
    #
    # GROUP + STYLE
    #
    # 同一 GROUP 的 STYLE 排在一起
    # =========================================

    # =========================================
    # JSON
    # =========================================
    timeline_data = []
    print(f"\n========== TIMELINE SEGMENTS ==========")
    for _, row in segments.iterrows():
        
        timeline_data.append(
            {"factory": str(row["ftytext_text"]), "group": str(row["group_text"]), "style": str(row["style_text"]),
             "start": row["start"].strftime("%Y-%m-%d"), "end": row["end"].strftime("%Y-%m-%d"),
             "quantity": float(row["quantity"]),"maxqty_day": float(row["maxqty_day"]),"minqty_day": float(row["minqty_day"]),
             "FMaterial_date": (row["FMaterial_date"].strftime("%Y-%m-%d") if pd.notna(row["FMaterial_date"]) else None),
             "delivery": (
                 row["delivery"].strftime("%Y-%m-%d") if pd.notna(row["delivery"]) else None),
             "delivery_details": delivery_details.get(
                 (row["ftytext_text"], row["group_text"], row["style_text"], row["_segment"],),
                 []),
             "customer": str(row["customer"] if pd.notna(row["customer"]) else ""),
             "buy": str(row["buy"] if pd.notna(row["buy"]) else ""),
             "season": str(row["season"] if pd.notna(row["season"]) else ""),
             "photo": request.build_absolute_uri(
                 settings.MEDIA_URL + str(row["photo"]).lstrip("/")) if pd.notna(
                 row["photo"]) and str(row["photo"]).strip() else "",
             # "photo": row["photo"] if pd.notna(row["photo"]) else "",
             })


    # =========================================
    # FACTORY → GROUP
    # =========================================
    factory_groups = {}

    for factory, group in (
    df[['ftytext_text', 'group_text', ]].dropna(subset=['ftytext_text', 'group_text', ]).drop_duplicates().sort_values(
        ['ftytext_text', 'group_text', ]).values):
        factory = str(factory).strip()
        group = str(group).strip()

        if not factory or not group:
            continue

        factory_groups.setdefault(factory, []).append(group)

    print('========== FACTORY GROUPS ==========')
    print(factory_groups)
    # print(timeline_data)
    # =========================================
    # Context
    # =========================================
    context = {
        'timeline_data': json.dumps(timeline_data, ensure_ascii=False),
        'daily_matrix': json.dumps(daily_matrix, ensure_ascii=False),
        'timeline_styles': json.dumps(styles, ensure_ascii=False),
        'factory_groups': json.dumps(factory_groups, ensure_ascii=False),
        'default_year': default_year,
        'default_month': default_month,
    }
    if is_ajax:
        return JsonResponse({
            'timeline_data': timeline_data,
            'daily_matrix': daily_matrix,
            'factory_groups': factory_groups,
        })

    return render(request, 'plan\\production_timeline.html', context)
def aps_timeline(request):
    today = date.today()

    # ============================================================
    # 顯示期間
    # 預設：從本月開始往後 6 個月
    # ============================================================
    period = request.GET.get('period', '6')
    try:
        period = int(period)
    except (TypeError, ValueError):
        period = 6

    if period not in (1, 3, 6):
        period = 6

    start_value = request.GET.get('start')

    if start_value:
        try:
            year, month = map(int, start_value.split('-'))
            date_from = date(year, month, 1)
        except (ValueError, TypeError):
            date_from = date(today.year, today.month, 1)
    else:
        date_from = date(today.year, today.month, 1)

    if date_from.month + period > 12:
        date_to = date(
            date_from.year + (date_from.month + period - 1) // 12,
            (date_from.month + period - 1) % 12 + 1,
            1,
        )
    else:
        date_to = date(
            date_from.year,
            date_from.month + period,
            1,
        )

    # ============================================================
    # AJAX
    # ============================================================
    is_ajax = request.headers.get(
        'X-Requested-With'
    ) == 'XMLHttpRequest'

    # ============================================================
    # Fcs_Dialy_APS
    # ============================================================
    qs = Fcs_Dialy.objects.filter(
        prod_date__gte=date_from,
        prod_date__lt=date_to,
    )

    # switch 忽略款：由前端刷新時傳入，直接在資料庫 QuerySet 過濾，
    # 避免同一天正常排單與轉款資料混在前端才處理。
    ignore_switch = request.GET.get('ignore_switch') == '1'
    if ignore_switch:
        qs = qs.exclude(switch_type__in=['NEW', 'CO'])

    qs = qs.values(
        'fty_text',
        'season_text',
        'group_text',
        'prod_date',
        'sequence',
        # 'style_text',
        'order_id',
        'qty_int',
        'pcs',
        'capacity_per_hour',
        'dailyqty_int',
        'days',
        'efficiency',
        'buy_text',
        'customer_text',
        'package_text',
        'pocrd_date',
        'mpo_text',
        # 'similar_text',
        'Similar_text',
        'standard_arrival_date',
        'expected_arrival_date',
        'target_fob',
        'unplanned_fob',
        'order_fob',
        'fob_float',
        'crd_month',
        'hours_used',
        'switch_time',
        'switch_type',
    )

    df = pd.DataFrame.from_records(qs)
    print(df,'===============================')
    # 以下是因為合并了兩個DAILY , 不使用APS DAILY, 但APS DAILY 還有另外一個作用，鎖定班組在使用
    df.rename(columns={
        "group_text": "line_name",
        "qty_int": "quantity_int",
        "pcs": "qty_int",
        "dailyqty_int": "target_qty",
        "pocrd_date": "latest_crd_date",
        "fob_float": "fob_unit",
        "Similar_text": "similar_text",
    }, inplace=True)
    # df.info()
    # ============================================================
    # 空資料
    # ============================================================

    if df.empty:
        context = {
            'aps_data': json.dumps([], ensure_ascii=False),
            'aps_summary': json.dumps({}, ensure_ascii=False),
            'factory_groups': json.dumps({}, ensure_ascii=False),
            'default_start': date_from.strftime('%Y-%m'),
            'default_period': period,
        }

        if is_ajax:
            return JsonResponse({
                'aps_data': [],
                'aps_summary': {},
                'factory_groups': {},
            })

        return render(
            request,
            'plan/aps_timeline.html',
            context,
        )

    df.rename(columns={"similar_text": "style_text"}, inplace=True)
    # df['style_text']=df['similar_text']
    # ============================================================
    # 日期 / 數字整理
    # ============================================================
    df['prod_date'] = pd.to_datetime(
        df['prod_date'],
        errors='coerce',
    )

    df['latest_crd_date'] = pd.to_datetime(
        df['latest_crd_date'],
        errors='coerce',
    )

    df['standard_arrival_date'] = pd.to_datetime(
        df['standard_arrival_date'],
        errors='coerce',
    )


    numeric_columns = [
        'quantity_int',
        'qty_int',
        'capacity_per_hour',
        'target_qty',
        'days',
        'efficiency',
        'target_fob',
        'unplanned_fob',
        'order_fob',
        'fob_unit',
        'hours_used',
        'switch_time',
    ]

    for column in numeric_columns:
        df[column] = pd.to_numeric(
            df[column],
            errors='coerce',
        ).fillna(0)

    text_columns = [
        'fty_text',
        'season_text',
        'line_name',
        'style_text',
        'order_id',
        'buy_text',
        'customer_text',
        'package_text',
        'mpo_text',
        # 'similar_text',
        'expected_arrival_date',
        'crd_month',
        'switch_type',
    ]

    for column in text_columns:
        df[column] = (
            df[column]
            .fillna('')
            .astype(str)
            .str.strip()
        )

    df = df.dropna(
        subset=['prod_date']
    ).copy()

    df = df.sort_values(
        [
            'line_name',
            'prod_date',
            'sequence',
        ],
        kind='stable',
    ).reset_index(drop=True)

    # ============================================================
    # STYLE PHOTO
    # ============================================================
    style_map, similar_map = get_style_photo_maps()

    df['photo'] = (df['style_text'].map(style_map))
    # ============================================================
    # Factory → GROUP
    #
    # 最新 APS 沒有 group 欄位，因此目前使用 line_name
    # 作為 GROUP / 班組顯示。
    # ============================================================
    factory_groups = {}

    for factory, line_name in (
        df[
            ['fty_text', 'line_name']
        ]
        .drop_duplicates()
        .sort_values(
            ['fty_text', 'line_name']
        )
        .values
    ):
        factory = str(factory).strip()
        line_name = str(line_name).strip()

        if not factory or not line_name:
            continue

        factory_groups.setdefault(
            factory,
            []
        ).append(line_name)

    # ============================================================
    # 每日資料
    # ============================================================
    aps_data = []

    for _, row in df.iterrows():
        aps_data.append({
            'factory': row['fty_text'],
            'season': row['season_text'],
            'line': row['line_name'],
            'date': row['prod_date'].strftime('%Y-%m-%d'),
            'photo': (request.build_absolute_uri(
                settings.MEDIA_URL + str(row['photo']).lstrip('/')) if pd.notna(
                row['photo']) and str(row['photo']).strip() else ''),
            'sequence': int(row['sequence'] or 0),
            'style': row['style_text'],
            'order_id': row['order_id'],
            'quantity': float(row['quantity_int']),
            'qty': float(row['qty_int']),
            'capacity_per_hour': float(row['capacity_per_hour']),
            'target_qty': float(row['target_qty']),
            'days': float(row['days']),
            'efficiency': float(row['efficiency']),
            'pcs': float(row['qty_int']),
            'buy': row['buy_text'],
            'customer': row['customer_text'],
            'package': row['package_text'],
            'latest_crd': (
                row['latest_crd_date'].strftime('%Y-%m-%d')
                if pd.notna(row['latest_crd_date'])
                else ''
            ),
            'mpo': row['mpo_text'],
            # 'similar': row['similar_text'],
            'standard_arrival': (
                row['standard_arrival_date'].strftime('%Y-%m-%d')
                if pd.notna(row['standard_arrival_date'])
                else ''
            ),
            'expected_arrival': row['expected_arrival_date'],
            'unplanned_fob': float(row['unplanned_fob']),
            'order_fob': float(row['order_fob']),
            'fob_unit': float(row['fob_unit']),
            'target_fob': float(row['target_fob']),
            'crd_month': row['crd_month'],
            'hours_used': float(row['hours_used']),
            'switch_time': float(row['switch_time']),
            'switch_type': row['switch_type'],
        })

    # ============================================================
    # Summary
    # ============================================================
    summary_df = df.copy()

    summary_df['style_key'] = (
        summary_df['style_text']
        .replace('', 'BLANK')
    )

    style_summary = []

    for style, group in summary_df.groupby(
        'style_key',
        sort=False,
    ):
        style_summary.append({
            'style': str(style),
            'season': ', '.join(
                sorted(
                    {
                        x for x in group['season_text']
                        if x
                    }
                )
            ),
            'lines': int(
                group['line_name'].nunique()
            ),
            'days': int(
                group['prod_date'].nunique()
            ),
            'quantity': float(
                group['quantity_int'].sum()
            ),
            'qty': float(
                group['qty_int'].sum()
            ),
            'hours': float(
                group['hours_used'].sum()
            ),
            'switch_hours': float(
                group['switch_time'].sum()
            ),
            'order_count': int(
                group['order_id']
                .replace('', pd.NA)
                .dropna()
                .nunique()
            ),
            'latest_crd': (
                group['latest_crd_date'].max().strftime('%Y-%m-%d')
                if group['latest_crd_date'].notna().any()
                else ''
            ),
        })

    season_summary = []

    for season, group in summary_df.groupby(
        'season_text',
        sort=False,
    ):
        season_summary.append({
            'season': str(season),
            'styles': int(
                group['style_text']
                .replace('', pd.NA)
                .dropna()
                .nunique()
            ),
            'lines': int(
                group['line_name'].nunique()
            ),
            'days': int(
                group['prod_date'].nunique()
            ),
            'quantity': float(
                group['quantity_int'].sum()
            ),
            'qty': float(
                group['qty_int'].sum()
            ),
            'hours': float(
                group['hours_used'].sum()
            ),
            'switch_hours': float(
                group['switch_time'].sum()
            ),
        })

    aps_summary = {'total_rows': int(len(df)),
        'styles': int(df['style_text'].replace('', pd.NA).dropna().nunique()),
        'seasons': int(df['season_text'].replace('', pd.NA).dropna().nunique()),
        'lines': int(df['line_name'].replace('', pd.NA).dropna().nunique()),
        'quantity': float(df['quantity_int'].sum()), 'qty': float(df['qty_int'].sum()),
        'hours': float(df['hours_used'].sum()),'target_fob': float(df['target_fob'].sum()),'target_qty': float(df['target_qty'].min()),'fob_unit': float(df['fob_unit'].min()),
        'switch_hours': float(df['switch_time'].sum()), 'style_summary': style_summary,
        'season_summary': season_summary, }

    # ============================================================
    # Context
    # ============================================================
    context = {
        'aps_data': json.dumps(
            aps_data,
            ensure_ascii=False,
        ),
        'aps_summary': json.dumps(
            aps_summary,
            ensure_ascii=False,
        ),
        'factory_groups': json.dumps(
            factory_groups,
            ensure_ascii=False,
        ),
        'default_start': date_from.strftime('%Y-%m'),
        'default_period': period,
    }
    holiday_dates = list(Holiday.objects.values_list('hdate_date', flat=True))

    context['holiday_dates'] = json.dumps([d.strftime('%Y-%m-%d') for d in holiday_dates])
    if is_ajax:
        return JsonResponse({
            'aps_data': aps_data,
            'aps_summary': aps_summary,
            'factory_groups': factory_groups,
        })

    return render(
        request,
        'plan/aps_timeline.html',
        context,
    )
