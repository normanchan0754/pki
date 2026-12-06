from collections import defaultdict
from datetime import date

from django.db.models import Sum, Min, Max
from django.http import JsonResponse

from .models.models_pki01 import Plan_erp, DialyFob, PO_prog_cal


def json_tnfoutput(request):
    today = date.today()

    # 1. 取得最後生產日期
    last_date = DialyFob.objects.order_by(
        '-prod_date'
    ).values_list('prod_date', flat=True).first()

    if not last_date:
        return JsonResponse([], safe=False)

    # 2. DialyFob 沒有 col_text
    daily_rows = list(
        DialyFob.objects.filter(
            prod_date=last_date,
            # mpo_text='MTNF2607-0489B',  # 測試完成後刪除
        ).values(
            'group_text',
            'fty_text',
            'style_text',
            'mpo_text',
        ).distinct()
    )

    if not daily_rows:
        return JsonResponse([], safe=False)

    # 3. 取得所有正在生產的 MPO
    mpo_list = list({
        row['mpo_text']
        for row in daily_rows
        if row['mpo_text']
    })

    if not mpo_list:
        return JsonResponse([], safe=False)

    # 4. 從 PO_prog_cal 取得 MPO + 色組 + 交期
    crd_rows = PO_prog_cal.objects.filter(
        section_text='E1M',
        mpo_text__in=mpo_list,
        unqc_int__gt=0,
        crd_date__gt=today,
        cus_text='TNF'
    ).values(
        'mpo_text',
        'col_text',
        'crd_date',
    ).distinct().order_by(
        'mpo_text',
        'col_text',
        'crd_date',
    )

    # 每個 MPO + 色組，保留最近 3 個不同交期
    mpo_crds = defaultdict(list)

    for item in crd_rows:
        key = (item['mpo_text'], item['col_text'])

        if len(mpo_crds[key]) < 3:
            mpo_crds[key].append(item['crd_date'])

    if not mpo_crds:
        return JsonResponse([], safe=False)

    # 5. MPO + 色組 + 交期，彙總訂單資料
    po_rows = PO_prog_cal.objects.filter(
        section_text='E1M',
        mpo_text__in=mpo_list,
        unqc_int__gt=0,
        crd_date__gt=today,
    ).values(
        'mpo_text',
        'col_text',
        'crd_date', ).annotate(order_qty=Sum('poqty_int'), qc_qty=Sum('qc_int'),
        customer=Min('cus_text'), season=Min('sea_text'), style=Min('style_text'),
        buy=Min('buy_text'), )

    po_data = {
        (
            item['mpo_text'],
            item['col_text'],
            item['crd_date'],
        ): item
        for item in po_rows
        if item['crd_date'] in mpo_crds[
            (item['mpo_text'], item['col_text'])
        ]
    }

    # 6. 從 Plan_erp 取得各組別、色組的目標日期
    groups = list({
        row['group_text'] for row in daily_rows
    })

    crd_list = list({
        crd
        for dates in mpo_crds.values()
        for crd in dates
    })

    plan_rows = Plan_erp.objects.filter(
        group_text__in=groups,
        mpo_text__in=mpo_list,
        plancrd_date__in=crd_list,
    ).values(
        'group_text',
        'mpo_text',
        'col_text',
        'plancrd_date',
    ).annotate(
        min_date=Min('plandate_date'),
        max_date=Max('plandate_date'),
        total_qty=Sum('planqty_int'),
    )

    plan_data = {
        (
            item['group_text'],
            item['mpo_text'],
            item['col_text'],
            item['plancrd_date'],
        ): item
        for item in plan_rows
    }

    # 7. 按 MPO + 色組 + 交期 合併
    merged = {}

    for row in daily_rows:
        group = row['group_text']
        mpo = row['mpo_text']
        factory = row['fty_text']

        # DialyFob 沒有色組，從 mpo_crds 取得
        for (key_mpo, col), dates in mpo_crds.items():
            if key_mpo != mpo:
                continue

            for crd in dates:
                key = (mpo, col, crd)

                po = po_data.get(key, {})
                plan = plan_data.get(
                    (group, mpo, col, crd), {}
                )
                # 確實安排該色組的組別才顯示在
                # 工厂、组别
                if not plan:
                    continue
                min_date = plan.get('min_date')
                max_date = plan.get('max_date')

                if key not in merged:
                    merged[key] = {'客戶': po.get('customer') or '', '季別': po.get('season') or '',
                        'STYLE': po.get('style') or '', 'BUY': po.get('buy') or '', 'MPO': mpo,
                        '色組': col, '交期': crd.isoformat(), '訂單數量': po.get('order_qty') or 0,
                        '登數分配': po.get('qc_qty') or 0, 'factories': set(), 'groups': set(),
                        'min_date': None, 'max_date': None, }

                item = merged[key]

                if factory:
                    item['factories'].add(factory)

                if group:
                    item['groups'].add(group)

                if min_date is not None:
                    if (
                        item['min_date'] is None
                        or min_date < item['min_date']
                    ):
                        item['min_date'] = min_date

                if max_date is not None:
                    if (
                        item['max_date'] is None
                        or max_date > item['max_date']
                    ):
                        item['max_date'] = max_date

    # 8. 輸出 JSON
    result = []

    for item in merged.values():
        result.append(
            {'客戶': item['客戶'], '季別': item['季別'], 'STYLE': item['STYLE'], 'BUY': item['BUY'],
                'MPO': item['MPO'], '色組': item['色組'], '交期': item['交期'],
                '訂單數量': item['訂單數量'],
                '工厂': ','.join(sorted(item['factories'])),
                '组别': ','.join(sorted(item['groups'])),
                '上線時間': (item['min_date'].isoformat() if item['min_date'] else None),
                '預計完成時間': (item['max_date'].isoformat() if item['max_date'] else None),'完成數量': item['登數分配'], })

    return JsonResponse(
        result,
        safe=False,
        json_dumps_params={'ensure_ascii': False},
    )