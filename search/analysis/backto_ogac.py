def execute(data, context):
    from pki.progress import Progress
    from datetime import date, timedelta
    from pki.models import PO_erp,Plan_erp,PO_prog_cal
    from pki.models import AnalysisResult
    from django.db.models import F, Q,OuterRef, Subquery
    task_id = data["task"]
    today = date.today()
    date_limit = today + timedelta(days=14)
    analysis_date = date.today()
    with Progress(
            task=task_id,
            module="BACKTO_OGAC",
            total=100,
            message="Starting..."
    ) as progress:
        # 1. 找出符合條件的 ERP 訂單
        po_qs = PO_erp.objects.filter(pocrd_date__gt=F('cpocrd_date'), cpocrd_date__gt=date_limit,
                                      customer_text='NIK', ftyarea_text='PKI').exclude(
            shipmode_text='SB').exclude(mpo_text__endswith="S").values('style_text', 'mpo_text',
                                                                       'cpo_text', 'col_text',
                                                                       'pono_text', 'poitem_text',
                                                                       'opoqty_int', 'pocrd_date',
                                                                       'cpocrd_date',
                                                                       'ftyname_text',
                                                                       'proctype_text',
                                                                       'podesc_text')

        results = []

        for po in po_qs:
            # 2. 用 CPO + 色組，找出符合數量及日期條件的最大目標日期
            target_date_limit = po['cpocrd_date'] - timedelta(days=7)

            plan = Plan_erp.objects.filter(cpo_text=po['cpo_text'], col_text=po['col_text'],
                plandate_date__lt=target_date_limit, planqty_int__gte=po['opoqty_int'], ).order_by(
                '-plandate_date').first()

            if not plan:
                continue

            progress.log(
                f"style {po['style_text']}"
            )
            # 3. 用客戶 P.O. + P.O. ITEM 查找 E1M 登數分配
            prog_qs = PO_prog_cal.objects.filter(po_text=po['pono_text'],
                poitem_text=po['poitem_text'], section_text='E1M', ).values('qc_int')

            factory=po['ftyname_text']
            style_text=po['style_text']
            mpo_text = po['mpo_text']
            cpo_text=po['cpo_text']
            col_text=po['col_text']
            opoqty_int= po['opoqty_int']
            pocrd_date=po['pocrd_date']
            cpocrd_date=po['cpocrd_date']
            plandate_date=plan.plandate_date
            planqty_int=plan.planqty_int
            pono_text=po['pono_text']
            poitem_text=po['poitem_text']
            prog_qs=list(prog_qs)


            days_crd = (pocrd_date - cpocrd_date).days if cpocrd_date else None

            if days_crd >= 20:
                level = 'LOW'
                score = 30

            elif days_crd >= 10:
                level = 'MEDIUM'
                score = 60

            else:
                level = 'HIGH'
                score = 90


            results.append(AnalysisResult(
                category='BACKTO_OGAC',
                level=level,
                score=score,
            title=(f'{factory} '
                   f'未排'), message=(f'FAC:{factory} ' f''
                                            f'STYLE:{style_text}  '
                                            f'CPO:{cpo_text} '
                                            f'COL: {col_text}，'
                                            f'CRD: {pocrd_date}，'
                                            f'OCRD: {cpocrd_date}，'
                                            f'QTY: {opoqty_int:.0f}，'
                                            f'PLAN: {plandate_date}，'
                                            f'PLAN QTY: {planqty_int:.0f}，'
                                      f'PLAN QTY: {pono_text}，'
                                      f'PLAN QTY: {poitem_text}，'
                                      f'PLAN QTY: {prog_qs}，'),
            reason=(f'BACKTO_OGAC：{style_text}；'), # f'目前為 Day {days_after_change}；'
            suggestion=('BACKTO_OGAC'), factory=factory, style=style_text,
            data={'type': 'BACKTO_OGAC',
                'style': style_text,
            }, analysis_date=analysis_date, ))

    # ==================================================
    # 15. 清除今天原有的 STYLE_CHANGE
    # ==================================================
    old_results = AnalysisResult.objects.filter(analysis_date=analysis_date,
        category='BACKTO_OGAC', )

    delete_ids = [obj.id for obj in old_results if obj.data.get('type') == 'BACKTO_OGAC']

    if delete_ids:
        AnalysisResult.objects.filter(id__in=delete_ids).delete()

    # ==================================================
    # 16. 寫入
    # ==================================================
    if results:
        AnalysisResult.objects.bulk_create(results)

    return results
