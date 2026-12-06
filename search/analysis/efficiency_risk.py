def execute(data, context):
    from datetime import date, timedelta
    from pki.progress import Progress
    task_id = data["task"]
    with Progress(
            task=task_id,
            module="EFFICIENCY_RISK",
            total=100,
            message="Starting..."
    ) as progress:

        try:
            progress.log("轉款效率分析")

            results = analyze_style_change_efficiency()
            progress.log("所有任務執行完畢。")

        except Exception as e:

            progress.log(
                f"轉款效率分析錯誤：{str(e)}",
                level="ERROR"
            )

            raise

def get_style_change_target_efficiency(
    wkie_float,
    day,
):
    if day < 3:
        return None

    # Day 10 及以上固定 50%
    if day >= 10:
        return 50

    if wkie_float < 0.5:
        targets = {
            3: 20,
            4: 30,
            5: 40,
            6: 50,
            7: 50,
            8: 50,
            9: 50,
        }

    elif wkie_float <= 1.5:
        targets = {
            3: 20,
            4: 25,
            5: 30,
            6: 40,
            7: 50,
            8: 50,
            9: 50,
        }

    elif wkie_float <= 2.0:
        targets = {
            3: 20,
            4: 25,
            5: 30,
            6: 35,
            7: 40,
            8: 45,
            9: 50,
        }

    else:
        targets = {
            3: 10,
            4: 15,
            5: 20,
            6: 25,
            7: 30,
            8: 40,
            9: 50,
        }

    return targets[day]

def analyze_style_change_efficiency(target_date=None):
    from datetime import date, timedelta
    from django.db.models import (Sum, F, Max,FloatField, ExpressionWrapper, Case, When, Value, )
    from pki.models import DialyFob, AnalysisResult
    from django.db.models import Q
    """
    換款後效率分析

    規則：
    1. 往前搜尋 30 天
    2. 找 target_date 當天目前的主款
    3. 從 target_date 往前追蹤目前主款
    4. 目前主款連續出現的第一天 = Day 0
    5. Day 0 當天即使有舊款，只計目前主款
    6. 當前效率 < 50% 才建立 AnalysisResult
    7. 一旦列入，保存 Day 0 ~ target_date 所有每日資料
    8. 效率：
         SUM(QTY × wkie_float)
         -------------------- × 100
              SUM(Hour)
    9. wkie_float：
         SUM(QTY × wkie_float)
         --------------------
              SUM(QTY)
    """
    analysis_date = date.today()
    # Model 最後一天有實際資料的日期
    target_date = (DialyFob.objects.filter(prod_date__isnull=False).exclude(mpo_text__endswith="S").aggregate(last_date=Max('prod_date'))['last_date'])

    if not target_date:
        return []

    LOOKBACK_DAYS = 30
    THRESHOLD = 50

    start_date = (
        target_date
        - timedelta(days=LOOKBACK_DAYS)
    )

    # ==================================================
    # 1. 一次 Query
    #
    # 查詢：
    # start_date ~ target_date
    #
    # 每日 / 工廠 / 班組 / 款號
    # ==================================================

    total_ie_expr = ExpressionWrapper(
        F('qty_int') * F('wkie_float'),
        output_field=FloatField(),
    )

    # ==================================================
    # target_date 當天有生產的「工廠 + 班組 + 款號」
    # ==================================================
    target_styles = list(
        DialyFob.objects.filter(prod_date=target_date, ).exclude(mpo_text__endswith="S").exclude(
            wkie_float=0).exclude(wkhour_float=0).exclude(group_text__isnull=True).exclude(
            group_text='').exclude(style_text__isnull=True).exclude(style_text='').values(
            'fty_text', 'group_text', 'style_text', ).distinct())

    target_condition = Q()

    for item in target_styles:
        target_condition |= Q(fty_text=item['fty_text'], group_text=item['group_text'],
            style_text=item['style_text'], )

    rows = list(DialyFob.objects.filter(prod_date__gte=start_date, prod_date__lte=target_date,
                                        prod_date__isnull=False, ).filter(target_condition).exclude(
        wkie_float=0, mpo_text__endswith="S").exclude(wkhour_float=0).exclude(
        group_text__isnull=True).exclude(group_text='').exclude(style_text__isnull=True).exclude(
        style_text='').values('prod_date', 'fty_text', 'group_text', 'style_text', ).annotate(
        qty=Sum('qty_int'), total_ie=Sum(total_ie_expr), hour=Sum('wkhour_float'), ).annotate(
        wkie_float=Case(When(qty__gt=0, then=ExpressionWrapper(F('total_ie') / F('qty'),
                                                               output_field=FloatField(), ), ),
                        default=Value(0.0), output_field=FloatField(), ), efficiency=Case(
            When(hour__gt=0, then=ExpressionWrapper(F('total_ie') / F('hour') * 100,
                                                    output_field=FloatField(), ), ),
            default=Value(0.0), output_field=FloatField(), ), ).order_by('fty_text', 'group_text',
                                                                         'prod_date',
                                                                         'style_text', ))

    if not rows:
        return []

    # ==================================================
    # 2. 整理：
    #
    # (factory, group)
    #     ↓
    # date
    #     ↓
    # style
    #     ↓
    # data
    # ==================================================

    workline_data  = {}

    for row in rows:

        workline_key = (
            row['fty_text'],
            row['group_text'],
        )

        prod_date = row['prod_date']

        workline_data.setdefault(workline_key, {}).setdefault(prod_date, {})[
            row['style_text']
        ] = row

    # ==================================================
    # 3. 找每條線 target_date 的當前款
    #
    # 如果同一天多款：
    # QTY 最大的款 = 當前主款
    #
    # 因為 DialyFob 沒有時間欄位，
    # 無法判斷當天最後實際生產的款。
    # ==================================================

    current_lines = {}

    for workline_key, date_data in workline_data .items():

        today_styles = date_data.get(
            target_date
        )

        if not today_styles:
            continue

        current_style = max(today_styles,
            key=lambda style: float(today_styles[style]['qty'] or 0), )

        current_lines[workline_key] = current_style

    # ==================================================
    # 4. 找目前款的 Day 0
    #
    # 從今天往前：
    #
    # 今天有 current_style
    #       ↓
    # 前一天有 → 繼續
    # 前一天沒有 → 停止
    #
    # 第一個連續日期 = Day 0
    # ==================================================

    analysis_targets = []

    for workline_key, current_style in current_lines.items():
        date_data = workline_data [workline_key]

        # ==============================================
        # 往前 30 天找目前款第一次出現的日期
        #
        # 中間沒有資料 = 休息日
        # 不可以因此中斷搜尋
        # ==============================================
        day0_date = None

        for check_date in sorted(date_data.keys()):
            if check_date < start_date:
                continue

            if check_date > target_date:
                continue

            styles = date_data.get(check_date, {})

            if current_style in styles:
                day0_date = check_date
                break

        # ----------------------------------------------
        # 找不到 Day 0
        # ----------------------------------------------
        if day0_date is None:
            continue

        # ----------------------------------------------
        # Day 0 至少要有目前款資料
        # ----------------------------------------------
        day0_row = (date_data.get(day0_date, {}).get(current_style))

        if not day0_row:
            continue

        analysis_targets.append({'workline_key': workline_key, 'current_style': current_style,
            'day0_date': day0_date, })
    # ==================================================
    # 5. 分析
    # ==================================================

    results = []

    for target in analysis_targets:

        factory, workline = target['workline_key']

        current_style = target[
            'current_style'
        ]

        day0_date = target[
            'day0_date'
        ]

        date_data = workline_data [
            target['workline_key']
        ]

        # ==================================================
        # 6. 找 Day 0 ~ 今天
        # ==================================================

        daily = []

        check_date = day0_date

        while check_date <= target_date:

            styles = date_data.get(
                check_date
            )

            if styles:

                row = styles.get(
                    current_style
                )

                if row:
                    qty = float(row['qty'] or 0)

                    total_ie = float(row['total_ie'] or 0)

                    hour = float(row['hour'] or 0)

                    wkie_float = float(row['wkie_float'] or 0)

                    efficiency = float(row['efficiency'] or 0)

                    # ==============================================
                    # Day 改為「目前款實際有生產資料的天數」
                    # 不計休息日 / 無資料日
                    # ==============================================
                    day_no = sum(
                        1 for d in date_data if (day0_date <= d <= check_date and current_style in date_data[d])) - 1

                    daily.append(
                        {'day': day_no, 'date': str(check_date), 'qty': int(qty), 'wkie_float': round(wkie_float, 4, ),
                            'total_ie': round(total_ie, 4, ), 'hour': round(hour, 2, ),
                            'efficiency': round(efficiency, 2, ), })

            check_date += timedelta(days=1)

        if not daily:
            continue

        # ==================================================
        # 7. 今天
        # ==================================================

        current = next(
            (
                x
                for x in daily
                if x['date']
                == str(target_date)
            ),
            None,
        )

        if current is None:
            continue

        current_efficiency = float(
            current['efficiency']
        )


        # ==================================================
        # 8.只從 Day 3 開始追蹤
        # ==================================================
        days_after_change = daily[-1]['day']

        if days_after_change < 3:
            continue

        # ==================================================
        # 目前 IE
        # ==================================================
        current_wkie = float(current['wkie_float'] or 0)

        # ==================================================
        # 取得目前 Day 的目標效率
        # ==================================================
        target_efficiency = (get_style_change_target_efficiency(current_wkie, days_after_change, ))

        if target_efficiency is None:
            continue

        # ==================================================
        # 實際效率未達目標 → 追蹤
        # ==================================================
        if current_efficiency >= target_efficiency:
            continue


        # ==================================================
        # 9. Day 0
        # ==================================================

        day0 = next(
            (
                x
                for x in daily
                if x['day'] == 0
            ),
            None,
        )

        day0_efficiency = (
            day0['efficiency']
            if day0
            else 0
        )

        # ==================================================
        # 10. 換款後天數
        # ==================================================

        days_after_change = (
            target_date - day0_date
        ).days
        days_after_change = daily[-1]['day'] if daily else 0
        # ==================================================
        # 11. 效率變化
        # ==================================================

        efficiency_change = round(
            current_efficiency
            - day0_efficiency,
            2,
        )

        # ==================================================
        # 12. Risk
        # ==================================================
        if days_after_change >= 10:
            level = 'HIGH'
            score = 90

        elif days_after_change >= 7:
            level = 'MEDIUM'
            score = 60

        else:
            level = 'LOW'
            score = 30
        # ==================================================
        # 13. 找換款前一款
        #
        # Day 0 前一天的主要款號
        # ==================================================

        old_style = ''

        previous_date = (
            day0_date
            - timedelta(days=1)
        )

        previous_styles = date_data.get(
            previous_date
        )

        if previous_styles:

            old_style = max(
                previous_styles,
                key=lambda style: float(
                    previous_styles[
                        style
                    ]['qty'] or 0
                ),
            )

        # ==================================================
        # 14. AnalysisResult
        # ==================================================
        # 修改DAILY 要顯示的最終內容：

        keep_keys = ['day', 'date','hour','qty', 'efficiency']
        daily = [{key: item[key] for key in keep_keys if key in item} for item in daily]

        results.append(
            AnalysisResult(

                category='EFFICIENCY',

                level=level,

                score=score,
                title=(
                    f'{factory}-{workline} '
                    f'換款後效率'
                ), message=(f'{factory}-{workline} ' f''
                            f'{old_style} → '
                            f'{current_style}，' f'換款後 '
                            f'Day {days_after_change}，'
                            f'QTY {current["qty"]}，'
                            f'IE {current_wkie:.2f}，'
                            f'效率 '
                            f'{current_efficiency:.2f}%，'),
                            # f'目標 '
                            # f'{target_efficiency:.2f}%'


                reason=(f'換款日：{day0_date}；'),
                       # f'目前為 Day {days_after_change}；'
                       # f'加權 IE：{current_wkie:.4f}；'
                       # # f'目標效率：{target_efficiency:.2f}%；'
                       # f'目前效率：{current_efficiency:.2f}%；'
                       # f'低於目標 '
                       # f'{target_efficiency - current_efficiency:.2f} 個百分點。'

                suggestion=(
                    '建議檢查換款準備、'
                    'IE工時、工序配置及現場生產異常。'
                ),

                factory=factory,

                style=current_style,

                data={

                    'type': 'STYLE_CHANGE',

                    'factory': factory,

                    # 'group': 'GROUP',
                    'workline': workline,

                    'old_style': old_style,

                    'new_style': current_style,

                    'change_date': str(
                        day0_date
                    ),

                    'current_date': str(
                        target_date
                    ),

                    'days_after_change':
                        days_after_change,

                    # 'threshold':
                    #     THRESHOLD,

                    'day0_efficiency':
                        day0_efficiency,

                    'current_efficiency':
                        current_efficiency,

                    # 'efficiency_change':
                    #     efficiency_change,

                    'daily': daily,
                    'current_qty': current['qty'],
                    # 'target_efficiency': target_efficiency,
                    # 'current_wkie_float': current_wkie,
                    # 'efficiency_gap': round(current_efficiency - target_efficiency, 2, ),
                },

                analysis_date=analysis_date,
            )
        )

    # ==================================================
    # 15. 清除今天原有的 STYLE_CHANGE
    # ==================================================

    old_results = AnalysisResult.objects.filter(
        analysis_date=analysis_date,
        category='EFFICIENCY',
    )

    delete_ids = [
        obj.id
        for obj in old_results
        if obj.data.get('type')
        == 'STYLE_CHANGE'
    ]

    if delete_ids:

        AnalysisResult.objects.filter(
            id__in=delete_ids
        ).delete()

    # ==================================================
    # 16. 寫入
    # ==================================================

    if results:

        AnalysisResult.objects.bulk_create(
            results
        )

    return results

