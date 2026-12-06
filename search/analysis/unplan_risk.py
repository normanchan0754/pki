def execute(data, context):
    from pki.progress import Progress
    from datetime import date, timedelta
    from pki.models import PO_prog_cal,AnalysisResult
    from django.db.models import F, Q
    task_id = data["task"]
    target_date = date.today()
    end_date = target_date + timedelta(days=45)
    analysis_date = date.today()
    with Progress(
            task=task_id,
            module="UNPLAN_RISK",
            total=100,
            message="Starting..."
    ) as progress:
        progress.log("未排風險分析")
        qs = (PO_prog_cal.objects.filter(section_text='E1M',crd_date__lt=end_date, crd_date__gte=target_date,
        unplan_int__gt=0, ftyarea_text='PKI').exclude(Q(ftyname_text='OM')|
        Q(shipmode_text='SB') |
        Q(buy_text__contains='S')).values("cus_text", "sea_text", "buy_text", "style_text",
        "crdmon_text", "crd_date", "shipmode_text", "fty_text", "poqty_int", "qty_int",
        "unplan_int", "planok_text", "ftyname_text", "ftystyle_text",
        "ftyarea_text","prd_f_int" ).order_by("crd_date"))

        rows = list(qs)
        if not rows:
            return []
        results = []
        for item in rows:
            factory = item["ftyname_text"]
            customer=item["cus_text"]
            buy=item["buy_text"]
            style= item["style_text"]
            crd_date=item["crd_date"]
            qty=item["qty_int"]
            unplan_qty=item["unplan_int"]

            crd_date = item["crd_date"]
            days_crd = (crd_date - analysis_date).days if crd_date else None

            if days_crd >= 30:
                level = 'LOW'
                score = 30

            elif days_crd >= 20:
                level = 'MEDIUM'
                score = 60

            else:
                level = 'HIGH'
                score = 90


            results.append(AnalysisResult(
                category='UNPLAN',
                level=level,
                score=score,
            title=(f'{factory} '
                   f'未排'), message=(f'FAC:{factory} ' f''
                                            f'CST:{customer}  '
                                            f'BUY:{buy} '
                                            f'STYLE: {style}，'
                                            f'CRD: {crd_date}，'
                                            f'QTY: {qty:.0f}，'
                                            f'UNPLAN:{unplan_qty:.0f} '), # f'目標 '
            reason=(f'未排STYLE：{style}；'), # f'目前為 Day {days_after_change}；'
            suggestion=('建議檢查排程'
                        '、材料期。'), factory=factory, style=style,
            data={'type': 'UNPLAN_PO', 'factory': factory,
                'style': style, 'BUY': buy,
                'CRD': str(crd_date),
                'QTY': qty, # 'threshold':
                'UNPLAN': unplan_qty,
            }, analysis_date=analysis_date, ))

    # ==================================================
    # 15. 清除今天原有的 STYLE_CHANGE
    # ==================================================
    old_results = AnalysisResult.objects.filter(analysis_date=analysis_date,
        category='UNPLAN', )

    delete_ids = [obj.id for obj in old_results if obj.data.get('type') == 'UNPLAN_PO']

    if delete_ids:
        AnalysisResult.objects.filter(id__in=delete_ids).delete()

    # ==================================================
    # 16. 寫入
    # ==================================================
    if results:
        AnalysisResult.objects.bulk_create(results)

    return results
