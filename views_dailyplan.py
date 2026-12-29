"""Daily Production Plan APIs and initial WORK_ORDER import."""
import json
from collections import defaultdict

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils.dateparse import parse_date
from django.shortcuts import render
from django.views.decorators.http import require_GET
from django.views.decorators.http import require_POST
from django.db.models.functions import Collate, Coalesce
from .models.models_pki01 import work_order, PO_erp, sizes,DocumentStatusLog
from .models.models_base import Group,FactoryCalendar
from datetime import date
from .models.models_daily_production import (DailyPlan, DailyPlanItem, DailyPlanItemSource,
                                             DailyPlanCapacity, DailyPlanGroupCapacity,
                                             DailyPlanDateCapacity, DailyPlanAllocation,
                                             DailyPlanChangeLog)
from .models.models_pmp import PMPPlan
# Daily production scheduling engine (merged from scheduler.py)
from datetime import timedelta
from django.db.models import Q, F, Sum, Count, Min, Max, OuterRef, Exists, Subquery, Value
from decimal import Decimal, ROUND_FLOOR, InvalidOperation
def get_daily_capacity(plan, group, plan_date):
    base = DailyPlanGroupCapacity.objects.get(plan=plan, group_text=group, )

    override = DailyPlanDateCapacity.objects.filter(plan=plan, group_text=group,
        plan_date=plan_date, ).first()

    if override:
        return override.capacity_int

    calendar = FactoryCalendar.objects.filter(factory_text='PKI', work_date=plan_date, ).first()

    if calendar:
        hours = calendar.total_hours
    else:
        hours = Decimal('0') if plan_date.weekday() == 6 else Decimal('8')

    return int((base.capacity_per_hour * hours).to_integral_value(rounding=ROUND_FLOOR))
def get_daily_capacities(plan, groups, dates):
    groups = list(set(groups))
    dates = list(dates)

    if not groups or not dates:
        return {}

    start_date = min(dates)
    end_date = max(dates)

    # 1. 每個 GROUP 的 PCS/HOUR
    hourly = {
        row.group_text: row.capacity_per_hour
        for row in DailyPlanGroupCapacity.objects.filter(
            plan=plan,
            group_text__in=groups,
        )
    }

    missing = set(groups) - set(hourly)
    if missing:
        raise ValueError(
            '尚未設定 GROUP 產能: ' + ', '.join(sorted(missing))
        )

    # 2. 每日 Override
    overrides = {
        (row.group_text, row.plan_date): row.capacity_int
        for row in DailyPlanDateCapacity.objects.filter(
            plan=plan,
            group_text__in=groups,
            plan_date__range=(start_date, end_date),
        )
    }

    # 3. PKI Factory Calendar
    calendars = {
        row.work_date: row.total_hours
        for row in FactoryCalendar.objects.filter(
            factory_text='PKI',
            work_date__range=(start_date, end_date),
        )
    }

    # 4. Python 記憶體計算
    result = {}

    for group in groups:
        for day in dates:
            key = (group, day)

            if key in overrides:
                result[key] = overrides[key]
                continue

            hours = calendars.get(day)

            if hours is None:
                hours = Decimal('0') if day.weekday() == 6 else Decimal('8')

            result[key] = int(
                (hourly[group] * hours).to_integral_value(
                    rounding=ROUND_FLOOR
                )
            )

    return result
class DailyPlanScheduler:
    # 排除了周日，能不能排是給日歷決定
    @staticmethod
    def _dates(plan):
        day = plan.start_date
        while day <= plan.end_date:
            yield day
            day += timedelta(days=1)
    @staticmethod
    def _ordered(items, mode):
        return sorted(items, key=lambda x: (x.sort_order, x.pk))
    # def _ordered(items, mode):
    #     if mode == DailyPlan.SortMode.MANUAL:
    #         return sorted(items, key=lambda x: (x.sort_order, x.pk))
    #
    #     if mode == DailyPlan.SortMode.COL_SIZE:
    #         return sorted(items, key=lambda x: (x.col_text or '', x.size_sn, x.size_text or '',
    #                                             x.sort_order, x.pk))
    #
    #     return sorted(items,
    #                   key=lambda x: (x.crd_date is None, x.crd_date or date.max, x.col_text or '',
    #                                  x.size_sn, x.size_text or '', x.sort_order, x.pk))
    @classmethod
    def reschedule(cls, plan_id):
        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改')
            if plan.start_date > plan.end_date:
                raise ValueError('開始日期不能晚於結束日期')

            items = list(DailyPlanItem.objects.select_for_update().filter(plan=plan))
            # groups = sorted({i.group_text for i in items})
            groups = sorted({i.actual_group_text for i in items})
            dates = list(cls._dates(plan))
            if not items:
                return {'allocated_qty': 0, 'unscheduled_qty': 0, 'groups': {}}
            capacities = {c.group_text: float(c.capacity_per_hour) for c in
                          DailyPlanGroupCapacity.objects.filter(plan=plan, group_text__in=groups)}


            available = get_daily_capacities(plan, groups, dates)
            daily_capacities = {group: {day.isoformat(): available[(group, day)] for day in dates}
                for group in groups}

            allocations = list(DailyPlanAllocation.objects.select_for_update().filter(
                item__plan=plan).select_related('item'))
            by_item = defaultdict(list)
            for a in allocations:
                by_item[a.item_id].append(a)
                if a.is_manual or a.item.locked:
                    if a.plan_date not in dates:
                        raise ValueError('鎖定數量位於排程日期範圍之外')
                    # available[(a.item.group_text, a.plan_date)] -= a.qty_int
                    available[(a.item.actual_group_text, a.plan_date)] -= a.qty_int

            for (g, d), remaining in available.items():
                if remaining < 0:
                    raise ValueError(f'{g} {d} 的人工鎖定數量超過產能')

            for item in items:
                fixed = sum(a.qty_int for a in by_item[item.pk] if a.is_manual or item.locked)
                if fixed > item.planqty_int:
                    raise ValueError(f'ITEM {item.pk} 鎖定數量超過排程數量')

            # 驗證完成後才清除非人工且非整筆鎖定的舊分配
            delete_ids = [a.pk for a in allocations if not a.is_manual and not a.item.locked]
            if delete_ids:
                DailyPlanAllocation.objects.filter(pk__in=delete_ids).delete()

            new_rows = []
            result = {}
            for group in groups:
                # group_items = cls._ordered([i for i in items if i.group_text == group],
                group_items = cls._ordered([i for i in items if i.actual_group_text == group],
                    plan.sort_mode)
                unscheduled = 0
                allocated = 0
                for item in group_items:
                    fixed = sum(a.qty_int for a in by_item[item.pk] if a.is_manual or item.locked)
                    needed = item.planqty_int - fixed
                    if item.locked:
                        unscheduled += needed
                        continue
                    for day in dates:
                        if needed <= 0:
                            break
                        # 若該日有人工記錄，不覆蓋該儲存格
                        if any(a.is_manual and a.plan_date == day for a in by_item[item.pk]):
                            continue
                        qty = min(needed, available[(group, day)])
                        if qty:
                            new_rows.append(
                                DailyPlanAllocation(item=item, plan_date=day, qty_int=qty,
                                    is_manual=False))
                            available[(group, day)] -= qty
                            needed -= qty
                            allocated += qty
                    unscheduled += needed
                result[group] = {'new_allocated_qty': allocated, 'unscheduled_qty': unscheduled, }

            DailyPlanAllocation.objects.bulk_create(new_rows, batch_size=1000)
            return {'allocated_qty': sum(x['new_allocated_qty'] for x in result.values()),
                'unscheduled_qty': sum(x['unscheduled_qty'] for x in result.values()),
                'groups': result, 'daily_capacities': daily_capacities, }
    @classmethod
    def update_cell(cls, item_id, plan_date, qty, changed_by=''):
        from datetime import date
        if isinstance(plan_date, str):
            plan_date = date.fromisoformat(plan_date)
        if type(qty) is not int or qty < 0:
            raise ValueError('QTY 必須是非負整數')
        with transaction.atomic():
            item = DailyPlanItem.objects.select_related('plan').get(pk=item_id)
            plan = DailyPlan.objects.select_for_update().get(pk=item.plan_id)
            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改')
            if not plan.start_date <= plan_date <= plan.end_date:
                raise ValueError('日期不在有效排程範圍')
            # limit = get_daily_capacity(plan, item.group_text, plan_date, )
            limit = get_daily_capacity(plan, item.actual_group_text, plan_date, )

            allocation, _ = DailyPlanAllocation.objects.select_for_update().get_or_create(item=item,
                plan_date=plan_date, defaults={'qty_int': 0, 'is_manual': True}, )
            old_qty = allocation.qty_int
            # total_day = sum(DailyPlanAllocation.objects.filter(item__plan=plan,
            #     item__group_text=item.group_text, plan_date=plan_date).values_list('qty_int',
            #                                                                        flat=True))
            total_day = sum(DailyPlanAllocation.objects.filter(item__plan=plan,
                item__actual_group_text=item.actual_group_text, plan_date=plan_date).values_list('qty_int',
                                                                                   flat=True))
            if total_day - old_qty + qty > limit:
                raise ValueError(f'每日產能不可超過 {limit} PCS')
            total_item = sum(
                DailyPlanAllocation.objects.filter(item=item).values_list('qty_int', flat=True))
            if total_item - old_qty + qty > item.planqty_int:
                raise ValueError('超過 ITEM 排程總數')
            allocation.qty_int = qty
            allocation.is_manual = True
            allocation.save(update_fields=['qty_int', 'is_manual', 'updated_at'])
            DailyPlanChangeLog.objects.create(plan=plan, item_id_snapshot=item.pk,
                allocation_id_snapshot=allocation.pk, plan_date=plan_date, action='EDIT_QTY',
                old_qty=old_qty, new_qty=qty, changed_by=changed_by, )
            return {'item_id': item.pk, 'date': plan_date.isoformat(), 'qty': qty}
    @classmethod
    def unlock_cell(cls, item_id, plan_date):
        from datetime import date
        if isinstance(plan_date, str):
            plan_date = date.fromisoformat(plan_date)
        with transaction.atomic():
            item = DailyPlanItem.objects.get(pk=item_id)
            plan = DailyPlan.objects.select_for_update().get(pk=item.plan_id)
            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改')
            allocation = DailyPlanAllocation.objects.select_for_update().filter(item=item,
                plan_date=plan_date).first()
            if not allocation:
                return {'unlocked': False}
            allocation.is_manual = False
            allocation.save(update_fields=['is_manual', 'updated_at'])
            DailyPlanChangeLog.objects.create(plan=plan, item_id_snapshot=item.pk,
                allocation_id_snapshot=allocation.pk, plan_date=plan_date, action='UNLOCK',
                old_qty=allocation.qty_int, new_qty=allocation.qty_int, )
            return {'unlocked': True}
GROUP_FIELDS = ('work_order_no', 'group_text', 'mpo_text', 'cpo_text', 'col_text', 'size_text',)
def fill_plan_sort_fields(rows):
    """
    為 WORK_ORDER 合併明細填充：
    crd_date：PO_erp 的最早交期
    size_sn：sizes.sn_int
    """

    if not rows:
        return rows

    # 1. SIZE 排序對照：CUSTOMER + SIZE
    size_names = {str(r['size_text'] or '').strip() for r in rows}

    size_map = {}

    size_rows = (sizes.objects.filter(name_text__in=size_names).values('name_text').annotate(
        size_sn=Min('sn_int')))

    for s in size_rows:
        size_map[str(s['name_text'] or '').strip()] = s['size_sn']

    # 2. CRD 對照：MPO + CPO + COL
    mpo_list = {r['mpo_text'] for r in rows}
    cpo_list = {r['cpo_text'] for r in rows}
    col_list = {r['col_text'] for r in rows}

    crd_map = {}

    po_rows = (
        PO_erp.objects.filter(mpo_text__in=mpo_list, cpo_text__in=cpo_list, col_text__in=col_list,
            pocrd_date__isnull=False, ).values('mpo_text', 'cpo_text', 'col_text').annotate(
            crd=Min('pocrd_date'), ftystyle_text=Min('ftystyle_text'), Similar_text=Min('Similar_text'),))

    po_map = {}

    for p in po_rows:
        key = (p['mpo_text'], p['cpo_text'], p['col_text'])
        po_map[key] = {'crd_date': p['crd'], 'ftystyle_text': p['ftystyle_text'] or '', 'Similar_text': p['Similar_text'] or '',}

    # 3. 回填
    for r in rows:
        size_key = str(r['size_text'] or '').strip()
        crd_key = (r['mpo_text'], r['cpo_text'], r['col_text'])
        r['size_sn'] = size_map.get(size_key, 9999)
        # r['crd_date'] = crd_map.get(crd_key)
        po_data = po_map.get(crd_key, {})
        r['crd_date'] = po_data.get('crd_date')
        r['ftystyle_text'] = po_data.get('ftystyle_text', '')
        r['Similar_text'] = po_data.get('Similar_text', '')

    return rows
def get_work_order_data(work_order_nos, group_text=None):
    if not work_order_nos:
        raise ValueError('請選擇至少一張 WD')
    three_months_ago = date.today() - timedelta(days=90)

    qs = work_order.objects.filter(work_order_no__in=work_order_nos,
        created_date__gte=three_months_ago, planstart_date__gt=date.today(), orderqty_int__gt=0, )

    if group_text:
        qs = qs.filter(group_text=group_text)
    qs = qs.values('id', *GROUP_FIELDS, 'style_text', 'customer_text', 'orderqty_int').order_by(
        'id')
    grouped = {}
    for row in qs.iterator(chunk_size=2000):
        key = tuple(row[field] for field in GROUP_FIELDS)
        qty = int(row['orderqty_int'] or 0)
        if qty < 0:
            raise ValueError(f"WORK_ORDER ID {row['id']} 數量小於零")
        if key not in grouped:
            grouped[key] = {**{field: row[field] for field in GROUP_FIELDS},
                'style_text': row['style_text'], 'customer_text': row['customer_text'],
                'orderqty_int': 0, 'sources': [], }
        target = grouped[key]
        if (target['style_text'] != row['style_text'] or target['customer_text'] != row[
            'customer_text']):
            raise ValueError(f'合併鍵對應不同 STYLE/CUSTOMER: {key}')
        target['orderqty_int'] += qty
        target['sources'].append({'work_order_id': row['id'], 'source_qty_int': qty})
    return list(grouped.values())
@transaction.atomic
def import_work_orders(plan_id, rows, actual_group_text):
    plan = DailyPlan.objects.select_for_update().get(pk=plan_id)

    if plan.status != DailyPlan.Status.DRAFT:
        raise ValueError('只有 DRAFT 可以匯入')

    if plan.items.exists():
        raise ValueError('排程已有明細，請使用後續同步功能')

    # 0 PCS 不建立 DailyPlanItem
    rows = [
        r for r in rows
        if r['planqty_int'] > 0
    ]

    if not rows:
        raise ValueError('沒有需要匯入的 PLAN QTY')

    rows = fill_plan_sort_fields(rows)

    # 所有明細使用目標 GROUP 作為 Actual GROUP
    items = [
        DailyPlanItem(
            plan=plan,
            style_text=r['style_text'],
            ftystyle_text=r.get('ftystyle_text') or '',
            Similar_text=r.get('Similar_text') or '',
            orderqty_int=r['orderqty_int'],
            planqty_int=r['planqty_int'],
            crd_date=r['crd_date'],
            size_sn=r['size_sn'],
            sort_order=index,
            actual_group_text=actual_group_text,
            **{field: r[field] for field in GROUP_FIELDS}
        )
        for index, r in enumerate(rows, start=1)
    ]

    DailyPlanItem.objects.bulk_create(items, batch_size=1000)

    # 取得新建明細 ID
    ids = {
        tuple(getattr(item, field) for field in GROUP_FIELDS): item.pk
        for item in DailyPlanItem.objects.filter(plan=plan)
    }

    # 僅保存本次真正匯入的來源數量
    sources = []

    for r in rows:
        key = tuple(r[field] for field in GROUP_FIELDS)
        item_id = ids[key]

        for source in r['sources']:
            if source['source_qty_int'] <= 0:
                continue

            sources.append(
                DailyPlanItemSource(
                    item_id=item_id,
                    work_order_id=source['work_order_id'],
                    source_qty_int=source['source_qty_int']
                )
            )

    DailyPlanItemSource.objects.bulk_create(
        sources,
        batch_size=2000
    )

    return {
        'created': len(items),
        'sources': len(sources),
        'total_qty': sum(r['planqty_int'] for r in rows)
    }
def _payload(request):
    try:
        return json.loads(request.body or '{}')
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError('JSON 格式錯誤') from exc
def _run(request, callback):
    try:
        return JsonResponse({'success': True, 'data': callback(_payload(request))})
    except (ValueError, TypeError, KeyError) as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=400)
@login_required
@require_POST
def dailyplan_reschedule(request):

    def execute(data):
        plan_id = int(data['plan_id'])

        with transaction.atomic():

            # 1. 取得 PLAN
            plan = DailyPlan.objects.select_for_update().get(
                pk=plan_id
            )

            # 2. 先將 END DATE 設定為 START DATE + 90 天
            plan.end_date = plan.start_date + timedelta(days=90)
            plan.save(update_fields=['end_date', 'updated_at'])

            # 3. 執行 REALLOCATE
            result = DailyPlanScheduler.reschedule(plan_id)

            if result is None:
                result = {}

            # 4. 查詢最後一天有安排數量的日期
            last_date = (
                DailyPlanAllocation.objects
                .filter(
                    item__plan_id=plan_id,
                    qty_int__gt=0
                )
                .aggregate(last_date=Max('plan_date'))
                ['last_date']
            )

            # 5. 只有全部數量排完，才縮短 END DATE
            unscheduled_qty = int(
                result.get('unscheduled_qty', 0) or 0
            )

            if unscheduled_qty == 0 and last_date:
                plan.end_date = last_date
                plan.save(update_fields=['end_date', 'updated_at'])

            # 6. 回傳最終 END DATE
            result['end_date'] = plan.end_date.isoformat()

            return result

    return _run(request, execute)
@login_required
@require_POST
def dailyplan_update_cell(request):
    return _run(request, lambda d: DailyPlanScheduler.update_cell(int(d['item_id']), d['plan_date'],
        d['qty'], request.user.get_username()))
@login_required
@require_POST


@login_required
@require_POST
def dailyplan_unlock_cell(request):
    return _run(request,
                lambda d: DailyPlanScheduler.unlock_cell(int(d['item_id']), d['plan_date']))
@login_required
@require_GET
def dailyplan_home(request):
    return render(request, 'weekplan/dailyplan.html')
@login_required
@require_GET
def dailyplan_plans(request):
    # 先取最近 100 個 PLAN，再批次統計總排程量及已安排量。
    rows = list(
        DailyPlan.objects.order_by('-id').values(
            'id', 'name', 'start_date', 'end_date', 'sort_mode', 'status'
        )[:100]
    )

    plan_ids = [p['id'] for p in rows]
    if not plan_ids:
        return JsonResponse({'success': True, 'data': []})

    # 不使用跨兩個一對多關係的 JOIN，避免 PLAN QTY 被 Allocation 筆數放大。
    plan_qty_map = {
        row['plan_id']: int(row['total_qty'] or 0)
        for row in DailyPlanItem.objects.filter(
            plan_id__in=plan_ids
        ).values('plan_id').annotate(total_qty=Sum('planqty_int'))
    }

    allocation_rows = (
        DailyPlanAllocation.objects.filter(
            item__plan_id__in=plan_ids,
            qty_int__gt=0,
        ).values('item__plan_id').annotate(
            allocated_qty=Sum('qty_int'),
            latest_plan_date=Max('plan_date'),
        )
    )
    allocation_map = {
        row['item__plan_id']: (
            int(row['allocated_qty'] or 0),
            row['latest_plan_date'],
        )
        for row in allocation_rows
    }

    # 僅隱藏「全部數量已安排」且「最晚安排日期早於今天」的 PLAN。
    today = date.today()
    rows = [
        p for p in rows
        if not (
            plan_qty_map.get(p['id'], 0) > 0
            and allocation_map.get(p['id'], (0, None))[0] == plan_qty_map.get(p['id'], 0)
            and allocation_map.get(p['id'], (0, None))[1] is not None
            and allocation_map[p['id']][1] < today
        )
    ]

    group_map = dict(
        DailyPlanItem.objects.filter(
            plan_id__in=[p['id'] for p in rows]
        ).values_list('plan_id', 'actual_group_text').distinct()
    )
    for p in rows:
        p['group_text'] = group_map.get(p['id'], '')
    return JsonResponse({'success': True, 'data': rows})

@login_required
@require_GET
def dailyplan_matrix(request):
    try:
        plan = DailyPlan.objects.get(
            pk=int(request.GET['plan_id'])
        )

        # 1. PLAN ITEMS
        items = list(
            DailyPlanItem.objects.filter(plan=plan)
            .order_by('actual_group_text', 'sort_order', 'id')
            .values(
                'id', 'work_order_no', 'style_text', 'ftystyle_text','Similar_text','group_text','actual_group_text',
                'mpo_text', 'cpo_text', 'col_text', 'size_text',
                'size_sn', 'planqty_int', 'orderqty_int',
                'crd_date', 'sort_order'
            )
        )

        # 2. ALLOCATIONS
        alloc = defaultdict(dict)

        for a in DailyPlanAllocation.objects.filter(
            item__plan=plan
        ).values(
            'item_id', 'plan_date', 'qty_int', 'is_manual'
        ):
            alloc[a['item_id']][a['plan_date'].isoformat()] = {
                'qty': a['qty_int'],
                'manual': a['is_manual'],
            }

        for item in items:
            item['allocations'] = alloc[item['id']]

        groups = sorted({item['actual_group_text'] for item in items})
        group_options = list(
            Group.objects.exclude(name__isnull=True,catolog_text='WORKLINE').exclude(name='').order_by('name').values_list(
                'name', flat=True).distinct())
        # 3. PLAN DATES（包括星期日）
        dates = []
        day = plan.start_date

        while day <= plan.end_date:
            dates.append(day)
            day += timedelta(days=1)

        # 4. GROUP PCS/HOUR
        hourly = {
            c.group_text: c.capacity_per_hour
            for c in DailyPlanGroupCapacity.objects.filter(
                plan=plan,
                group_text__in=groups
            )
        }

        capacities = {
            group: float(qty)
            for group, qty in hourly.items()
        }

        # 5. DAILY CAPACITY OVERRIDES
        overrides = defaultdict(dict)
        override_map = {}

        for c in DailyPlanDateCapacity.objects.filter(
            plan=plan,
            group_text__in=groups,
            plan_date__range=(plan.start_date, plan.end_date)
        ):
            date_key = c.plan_date.isoformat()

            overrides[c.group_text][date_key] = c.capacity_int
            override_map[(c.group_text, c.plan_date)] = c.capacity_int

        # 6. FACTORY CALENDAR
        calendar_map = {}
        calendar_hours = {}

        for c in FactoryCalendar.objects.filter(
            factory_text='PKI',
            work_date__range=(plan.start_date, plan.end_date)
        ):
            date_key = c.work_date.isoformat()

            calendar_map[date_key] = {
                'work_hours': float(c.work_hours),
                'ot_hours': float(c.ot_hours),
                'is_workday': c.is_workday,
            }

            calendar_hours[c.work_date] = c.total_hours

        # 7. CALCULATE DAILY CAPACITIES
        daily_capacities = {}

        for group in groups:
            daily_capacities[group] = {}

            if group not in hourly:
                raise ValueError(
                    f'GROUP {group} 尚未設定 PCS/HOUR'
                )

            for day in dates:
                date_key = day.isoformat()
                override_key = (group, day)

                # Override 優先
                if override_key in override_map:
                    capacity = override_map[override_key]

                else:
                    # 沒有 Calendar 時，星期日 0H，其他 8H
                    hours = calendar_hours.get(day)

                    if hours is None:
                        hours = (
                            Decimal('0')
                            if day.weekday() == 6
                            else Decimal('8')
                        )

                    capacity = int(
                        (
                            hourly[group] * hours
                        ).to_integral_value(
                            rounding=ROUND_FLOOR
                        )
                    )

                daily_capacities[group][date_key] = capacity

        # 8. JSON
        return JsonResponse({
            'success': True,
            'data': {
                'plan': {
                    'id': plan.id,
                    'name': plan.name,
                    'start_date': plan.start_date.isoformat(),
                    'end_date': plan.end_date.isoformat(),
                    'sort_mode': DailyPlan.SortMode.MANUAL,
                    'status': plan.status,
                },
                'items': items, 'group_options': group_options,
                'capacities': capacities,
                'overrides': overrides,
                'daily_capacities': daily_capacities,
                'calendar': calendar_map,
            }
        })

    except (ValueError, KeyError, DailyPlan.DoesNotExist) as exc:
        return JsonResponse({
            'success': False,
            'error': str(exc)
        }, status=400)

@login_required
@require_POST
def dailyplan_sort(request):
    def save(data):
        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(pk=int(data['plan_id']))
            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改')
            mode = data['sort_mode']
            if mode not in DailyPlan.SortMode.values:
                raise ValueError('無效排序方式')
            plan.sort_mode = mode
            plan.save(update_fields=['sort_mode', 'updated_at'])
            return {'sort_mode': mode}
    return _run(request, save)
@login_required
@require_GET
def dailyplan_workorders(request):
    """Search WD summaries from target and support groups."""

    mode = request.GET.get('mode')

    # GROUP 下拉選單
    if mode == 'groups':
        groups = list(
            work_order.objects
            .exclude(group_text__isnull=True)
            .exclude(group_text='')
            .order_by('group_text')
            .values_list('group_text', flat=True)
            .distinct()
        )
        return JsonResponse({'success': True, 'data': groups})

    group = request.GET.get('group', '').strip()

    if not group:
        return JsonResponse(
            {'success': False, 'error': '請先選擇 GROUP'},
            status=400
        )

    # PLAN NAME
    if mode == 'next_name':
        now = date.today()
        prefix = f'{group}-{now:%y%m}-'

        existing = DailyPlan.objects.filter(
            name__startswith=prefix
        ).values_list('name', flat=True)

        used = set()

        for name in existing:
            suffix = name[len(prefix):]
            if suffix.isdigit():
                used.add(int(suffix))

        n = max(used, default=0) + 1

        return JsonResponse({
            'success': True,
            'data': {'name': f'{prefix}{n:03d}'}
        })

    support_group = request.GET.get('support_group', '').strip()

    source_groups = [group]

    if support_group and support_group != group:
        source_groups.append(support_group)

    keyword = request.GET.get('keyword', '').strip()

    today = date.today()
    three_months_ago = today - timedelta(days=90)

    status_qs = DocumentStatusLog.objects.filter(
        doc_type='WORKORDER',
        process='PRODUCTION',
        doc_no=OuterRef('work_order_no')
    )

    # 每筆 WORK_ORDER ID 已使用的 source_qty_int
    source_used_subquery = (
        DailyPlanItemSource.objects
        .filter(work_order_id=OuterRef('pk'))
        .order_by()
        .values('work_order_id')
        .annotate(total=Sum('source_qty_int'))
        .values('total')[:1]
    )

    qs = (
        work_order.objects
        .filter(
            group_text__in=source_groups,
            created_date__gte=three_months_ago,
            planstart_date__gt=today,
            orderqty_int__gt=0
        )
        .filter(~Exists(status_qs))
        .annotate(
            source_planned_qty=Subquery(source_used_subquery)
        )
    )

    if keyword:
        qs = qs.filter(
            Q(work_order_no__icontains=keyword)
            | Q(style_text__icontains=keyword)
            | Q(mpo_text__icontains=keyword)
            | Q(cpo_text__icontains=keyword)
        )

    proctype_subquery = (
        PO_erp.objects
        .filter(mpo_text=OuterRef('first_mpo'))
        .order_by()
        .values('mpo_text')
        .annotate(max_proctype=Max('proctype_text'))
        .values('max_proctype')[:1]
    )

    rows = list(qs.values('group_text', 'work_order_no').annotate(qty=Sum('orderqty_int'),
        generated_plan_qty=Coalesce(Sum('source_planned_qty'), Value(0)), source_count=Count('id'),
        first_buy=Min('buy_text'), first_style=Min('style_text'), first_mpo=Min('mpo_text'),
        col_count=Count('col_text', distinct=True), earliest_planstart=Min('planstart_date'),
        size_count=Count('size_text', distinct=True), ).annotate(
        proctype_text=Subquery(proctype_subquery))# 只保留 UNPLANNED QTY > 0
                                                        .filter(
        generated_plan_qty__lt=F('qty')).order_by('work_order_no')[:200])

    for row in rows:
        pc_qty = int(row['qty'] or 0)
        plan_qty = int(row['generated_plan_qty'] or 0)

        row['generated_plan_qty'] = plan_qty
        row['unplanned_qty'] = max(0, pc_qty - plan_qty)

    return JsonResponse({'success': True, 'data': rows})

def subtract_factory_workdays(base_date, workdays=3):
    current = base_date
    remaining = workdays

    while remaining > 0:
        current -= timedelta(days=1)

        calendar_workday = FactoryCalendar.objects.filter(
            factory_text='PKI',
            work_date=current
        ).values_list('is_workday', flat=True).first()

        # 沒有 Calendar 記錄時，星期日休息，其餘視為工作日
        is_workday = (
            calendar_workday
            if calendar_workday is not None
            else current.weekday() != 6
        )

        if is_workday:
            remaining -= 1

    return current
def normalize_work_order_selections(raw, target_group, support_group=''):
    if not isinstance(raw, list) or not raw or len(raw) > 200:
        raise ValueError('請選擇 1 至 200 張 WD')

    allowed_groups = {target_group}
    if support_group:
        allowed_groups.add(support_group)

    selections = []
    seen = set()

    for row in raw:
        if not isinstance(row, dict):
            raise ValueError('WD 選擇格式錯誤')

        source_group = str(row.get('group_text') or '').strip()
        wd = str(row.get('work_order_no') or '').strip()

        if not source_group or not wd:
            raise ValueError('來源 GROUP 或 WD 不可為空')

        if source_group not in allowed_groups:
            raise ValueError(f'{source_group} 不屬於目前 PLAN 或 SUPPORT GROUP')

        key = (source_group, wd)
        if key not in seen:
            seen.add(key)
            selections.append(key)

    return selections


def get_work_order_remaining_data(selections):
    """
    以 work_order.id 為單位，扣除所有 PLAN 已經使用的 source_qty_int。
    回傳的 planqty_int 預設為目前剩餘 UNPLAN QTY。
    """
    if not selections:
        raise ValueError('請選擇至少一張 WD')

    today = date.today()
    three_months_ago = today - timedelta(days=90)

    selection_filter = Q()
    selected_pairs = set(selections)

    for source_group, wd in selections:
        selection_filter |= Q(
            group_text=source_group,
            work_order_no=wd
        )

    status_qs = DocumentStatusLog.objects.filter(
        doc_type='WORKORDER',
        process='PRODUCTION',
        doc_no=OuterRef('work_order_no')
    )

    qs = work_order.objects.filter(
        selection_filter,
        created_date__gte=three_months_ago,
        planstart_date__gt=today,
        orderqty_int__gt=0
    ).filter(~Exists(status_qs))

    raw_rows = list(
        qs.values(
            'id',
            *GROUP_FIELDS,
            'style_text',
            'customer_text',
            'orderqty_int',
            'planstart_date'
        ).order_by('id')
    )

    if not raw_rows:
        raise ValueError('找不到有效的 WORK_ORDER')

    source_ids = [row['id'] for row in raw_rows]

    # 精確統計每個原始 WORK_ORDER ID 已納入 PLAN 的數量
    used_map = dict(
        DailyPlanItemSource.objects.filter(
            work_order_id__in=source_ids
        ).values('work_order_id')
        .annotate(total=Sum('source_qty_int'))
        .values_list('work_order_id', 'total')
    )

    grouped = {}
    found_pairs = set()
    earliest_planstart = None

    for row in raw_rows:
        work_order_id = row['id']
        source_group = row['group_text']
        wd = row['work_order_no']

        order_qty = int(row['orderqty_int'] or 0)
        planned_qty = int(used_map.get(work_order_id) or 0)

        # 尚未納入任何 PLAN 的剩餘數量
        remaining_qty = max(0, order_qty - planned_qty)

        if remaining_qty > 0:
            found_pairs.add((source_group, wd))

            planstart = row['planstart_date']
            if planstart and (
                earliest_planstart is None
                or planstart < earliest_planstart
            ):
                earliest_planstart = planstart

        key = tuple(row[field] for field in GROUP_FIELDS)

        if key not in grouped:
            grouped[key] = {
                **{field: row[field] for field in GROUP_FIELDS},
                'style_text': row['style_text'],
                'customer_text': row['customer_text'],
                'orderqty_int': 0,
                'planned_qty_int': 0,
                'unplanned_qty_int': 0,
                'planqty_int': 0,
                'sources': [],
            }

        target = grouped[key]

        if (
            target['style_text'] != row['style_text']
            or target['customer_text'] != row['customer_text']
        ):
            raise ValueError(f'合併鍵對應不同 STYLE/CUSTOMER: {key}')

        target['orderqty_int'] += order_qty
        target['planned_qty_int'] += planned_qty
        target['unplanned_qty_int'] += remaining_qty
        target['planqty_int'] += remaining_qty

        if remaining_qty > 0:
            target['sources'].append({
                'work_order_id': work_order_id,
                'source_qty_int': remaining_qty,
            })

    # 檢查所選 WD 是否仍有未排數量
    missing_pairs = selected_pairs - found_pairs

    if missing_pairs:
        labels = ', '.join(
            f'{group}/{wd}'
            for group, wd in sorted(missing_pairs)
        )
        raise ValueError(
            f'以下 WORK_ORDER 已無有效 UNPLAN QTY：{labels}'
        )

    rows = [
        row for row in grouped.values()
        if row['unplanned_qty_int'] > 0
    ]

    if not rows:
        raise ValueError('所選 WORK_ORDER 沒有剩餘未排數量')

    rows.sort(
        key=lambda r: (
            r['group_text'] or '',
            r['work_order_no'] or '',
            r['mpo_text'] or '',
            r['cpo_text'] or '',
            r['col_text'] or '',
            r['size_text'] or '',
        )
    )

    return rows, earliest_planstart

@login_required
@require_POST
def dailyplan_preview(request):

    def preview(data):
        group_text = str(data.get('group_text') or '').strip()
        support_group = str(data.get('support_group') or '').strip()

        if not group_text:
            raise ValueError('請先選擇 GROUP')

        selections = normalize_work_order_selections(
            data.get('work_orders'),
            group_text,
            support_group
        )

        rows, earliest_planstart = get_work_order_remaining_data(
            selections
        )
        rows = fill_plan_sort_fields(rows)
        if not earliest_planstart:
            raise ValueError('找不到有效的 WORK_ORDER PLANSTART_DATE')

        suggested_start_date = subtract_factory_workdays(
            earliest_planstart,
            workdays=3
        )

        items = []

        for r in rows:
            items.append({
                **{f: r[f] for f in GROUP_FIELDS},
                'style_text': r['style_text'], 'ftystyle_text': r.get('ftystyle_text', ''),
                'Similar_text': r.get('Similar_text', ''),'orderqty_int': r['orderqty_int'],
                'planned_qty_int': r['planned_qty_int'],
                'unplanned_qty_int': r['unplanned_qty_int'],
                'planqty_int': r['planqty_int'],
                'source_count': len(r['sources']),
            })

        return {
            'items': items,
            'item_count': len(items),
            'source_count': sum(x['source_count'] for x in items),
            'total_order_qty': sum(r['orderqty_int'] for r in rows),
            'total_planned_qty': sum(r['planned_qty_int'] for r in rows),
            'total_unplanned_qty': sum(r['unplanned_qty_int'] for r in rows),
            'total_qty': sum(r['planqty_int'] for r in rows),
            'groups': sorted({r['group_text'] for r in rows}),
            'earliest_planstart': earliest_planstart.isoformat(),
            'suggested_start_date': suggested_start_date.isoformat(),
        }

    return _run(request, preview)
@login_required
@require_POST
def dailyplan_create_import(request):

    def create(data):
        name = str(data.get('name') or '').strip()
        start = parse_date(str(data.get('start_date') or ''))

        if not name or len(name) > 100:
            raise ValueError('請輸入有效的排程名稱')

        if not start:
            raise ValueError('請輸入有效的 START DATE')

        end = start + timedelta(days=90)

        group_text = str(data.get('group_text') or '').strip()
        support_group = str(data.get('support_group') or '').strip()

        if not group_text:
            raise ValueError('必須指定 GROUP')

        selections = normalize_work_order_selections(
            data.get('work_orders'),
            group_text,
            support_group
        )

        plan_items = data.get('plan_items')

        if not isinstance(plan_items, list) or not plan_items:
            raise ValueError('缺少 PREVIEW PLAN QTY 資料')

        capacity = data.get('capacity', 9)
        mode = DailyPlan.SortMode.MANUAL

        if type(capacity) is not int or capacity < 0:
            raise ValueError('產能必須為非負整數')

        if mode not in DailyPlan.SortMode.values:
            raise ValueError('排序方式無效')

        with transaction.atomic():

            # 1. 鎖定所選的原始 WORK_ORDER
            selection_filter = Q()

            for source_group, wd in selections:
                selection_filter |= Q(
                    group_text=source_group,
                    work_order_no=wd
                )

            today = date.today()
            three_months_ago = today - timedelta(days=90)

            status_qs = DocumentStatusLog.objects.filter(
                doc_type='WORKORDER',
                process='PRODUCTION',
                doc_no=OuterRef('work_order_no')
            )

            locked_ids = list(
                work_order.objects
                .select_for_update()
                .filter(
                    selection_filter,
                    created_date__gte=three_months_ago,
                    planstart_date__gt=today,
                    orderqty_int__gt=0
                )
                .filter(~Exists(status_qs))
                .order_by('id')
                .values_list('id', flat=True)
            )

            if not locked_ids:
                raise ValueError('找不到有效 WORK_ORDER')

            # 2. 鎖定後重新計算最新 UNPLAN QTY
            rows, earliest_planstart = get_work_order_remaining_data(
                selections
            )

            # 3. 驗證 PREVIEW 傳入的明細
            submitted = {}

            for item in plan_items:
                if not isinstance(item, dict):
                    raise ValueError('PLAN ITEM 格式錯誤')

                key = tuple(
                    item.get(field)
                    for field in GROUP_FIELDS
                )

                if key in submitted:
                    raise ValueError('PREVIEW 有重複明細')

                qty = item.get('planqty_int')

                if type(qty) is not int or qty < 0:
                    raise ValueError('PLAN QTY 必須是非負整數')

                submitted[key] = qty

            current_keys = {
                tuple(r[field] for field in GROUP_FIELDS)
                for r in rows
            }

            if set(submitted) != current_keys:
                raise ValueError(
                    'WORK_ORDER 明細已發生變化，請重新執行 PREVIEW'
                )

            # 4. 把修改後的 PLAN QTY 分配到原始 WORK_ORDER ID
            for r in rows:
                key = tuple(r[field] for field in GROUP_FIELDS)
                plan_qty = submitted[key]

                if plan_qty > r['unplanned_qty_int']:
                    raise ValueError(
                        f"{r['work_order_no']} "
                        f"{r['size_text']} PLAN QTY 超過 UNPLAN QTY"
                    )

                r['planqty_int'] = plan_qty

                remaining_to_take = plan_qty
                selected_sources = []

                # 按 WORK_ORDER ID 順序分配數量
                for source in r['sources']:
                    take_qty = min(
                        remaining_to_take,
                        source['source_qty_int']
                    )

                    if take_qty > 0:
                        selected_sources.append({
                            'work_order_id': source['work_order_id'],
                            'source_qty_int': take_qty
                        })

                        remaining_to_take -= take_qty

                    if remaining_to_take == 0:
                        break

                if remaining_to_take > 0:
                    raise ValueError(
                        f"{r['work_order_no']} "
                        f"來源數量不足，請重新 PREVIEW"
                    )

                # 只保留本次真正要匯入的來源數量
                r['sources'] = selected_sources

            total_qty = sum(
                r['planqty_int'] for r in rows
            )

            if total_qty <= 0:
                raise ValueError('本次 PLAN QTY 必須大於零')

            source_groups = sorted({
                r['group_text'] for r in rows
            })

            # 5. 鎖定目標 GROUP 的舊產能記錄
            DailyPlanCapacity.objects.get_or_create(
                group_text=group_text,
                defaults={'capacity_int': capacity}
            )

            list(
                DailyPlanCapacity.objects
                .select_for_update()
                .filter(group_text=group_text)
            )

            # 6. 同一 PLAN NAME + 目標 GROUP 不可重複
            conflicts = DailyPlanItem.objects.filter(
                actual_group_text=group_text,
                plan__name=name,
                plan__status__in=[
                    DailyPlan.Status.DRAFT,
                    DailyPlan.Status.CONFIRMED
                ],
                plan__start_date__lte=end,
                plan__end_date__gte=start
            ).values_list(
                'actual_group_text',
                flat=True
            ).distinct()

            if conflicts.exists():
                raise ValueError(
                    '相同 PLAN NAME 與 GROUP 已有重疊日期的有效排程'
                )

            # 7. 建立 PLAN
            plan = DailyPlan.objects.create(
                name=name,
                start_date=start,
                end_date=end,
                sort_mode=mode
            )

            # 只建立目標 GROUP 的產能
            DailyPlanGroupCapacity.objects.create(
                plan=plan,
                group_text=group_text,
                capacity_int=capacity,
                capacity_per_hour=Decimal('9.00')
            )

            # 8. 匯入修改後數量
            imported = import_work_orders(
                plan.id,
                rows,
                group_text
            )

            return {
                'plan_id': plan.id,
                **imported,
                'groups': [group_text],
                'source_groups': source_groups,
                'start_date': plan.start_date.isoformat(),
                'end_date': plan.end_date.isoformat(),
                'total_qty': total_qty,
                'capacity_note': 'Plan created. Please run Reallocate.'
            }

    return _run(request, create)
@login_required
@require_POST
def dailyplan_update_capacity(request):
    def save(data):
        plan_id = int(data['plan_id'])
        group_text = str(data['group_text']).strip()
        plan_date = parse_date(str(data['plan_date']))
        capacity = data['capacity']

        if not group_text:
            raise ValueError('GROUP 不可為空')

        if not plan_date:
            raise ValueError('日期格式錯誤')

        if type(capacity) is not int or capacity < 0:
            raise ValueError('產能必須為非負整數')

        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(pk=plan_id)

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改產能')

            if not plan.start_date <= plan_date <= plan.end_date:
                raise ValueError('日期不在排程範圍')

            if plan_date.weekday() == 6:
                raise ValueError('星期日不可安排產能')
            used = (DailyPlanAllocation.objects.filter(item__plan=plan,
                item__actual_group_text=group_text, plan_date=plan_date).aggregate(
                total=Sum('qty_int'))['total'] or 0)

            if capacity < used:
                raise ValueError(f'當天已安排 {used} PCS，'
                                 f'產能不可低於已安排數量')

            DailyPlanDateCapacity.objects.update_or_create(plan=plan, group_text=group_text,
                                                           plan_date=plan_date,
                                                           defaults={'capacity_int': capacity})

            return {'group_text': group_text, 'plan_date': plan_date.isoformat(),
                'capacity': capacity, 'used': used, 'remaining': capacity - used}
    return _run(request, save)

def get_factory_hours(day, calendar_map):
    calendar = calendar_map.get(day)

    if calendar is None:
        return Decimal('0') if day.weekday() == 6 else Decimal('8')

    if not calendar.is_workday:
        return Decimal('0')

    return calendar.work_hours + calendar.ot_hours

@login_required
@require_POST
def dailyplan_update_settings(request):

    def save(data):
        plan_id = int(data['plan_id'])
        name = str(data.get('name', '')).strip()
        start = parse_date(str(data.get('start_date', '')))
        end = parse_date(str(data.get('end_date', '')))
        capacities = data.get('capacities', {})
        clear_manual_capacity = data.get('clear_manual_capacity') is True
        print(f'clear_manual_capacity:{clear_manual_capacity}')
        if not name or len(name) > 100:
            raise ValueError('PLAN NAME 不正確')

        if not start or not end or start > end:
            raise ValueError('日期範圍錯誤')

        if (end - start).days > 365:
            raise ValueError('日期範圍不可超過一年')

        if not isinstance(capacities, dict):
            raise ValueError('GROUP 產能格式錯誤')

        with transaction.atomic():

            plan = DailyPlan.objects.select_for_update().get(
                pk=plan_id
            )

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 可以修改')

            old_start = plan.start_date
            old_end = plan.end_date

            delta = start - old_start
            shifting = delta.days != 0

            if shifting and end != old_end + delta:
                raise ValueError(
                    '日期平移時，END DATE 必須同步移動相同天數'
                )

            groups = set(DailyPlanItem.objects.filter(plan=plan).values_list('actual_group_text',
                                                                             flat=True).distinct())

            if set(capacities) != groups:
                raise ValueError('GROUP 產能資料不完整')

            # 1. 驗證 PCS/HOUR
            normalized = {}

            for group, qty in capacities.items():
                try:
                    value = Decimal(str(qty))
                except (ValueError, TypeError, InvalidOperation):
                    raise ValueError(f'{group} 產能格式錯誤')

                if (
                    not value.is_finite()
                    or value < 0
                    or value > Decimal('9999999.99')
                    or value.as_tuple().exponent < -2
                ):
                    raise ValueError(
                        f'{group} PCS/HOUR 必須是非負數，最多兩位小數'
                    )

                normalized[group] = value

            if shifting:
                new_overrides = []

                if not clear_manual_capacity:
                    # 未勾選：保留手動每日產能，按工作日順序移動
                    calendar_map = {c.work_date: c for c in
                        FactoryCalendar.objects.filter(factory_text='PKI',
                            work_date__range=(min(old_start, start), max(old_end, end),))}
                    def working_dates(first_day, last_day):
                        result = []
                        day = first_day

                        while day <= last_day:
                            if get_factory_hours(day, calendar_map) > 0:
                                result.append(day)
                            day += timedelta(days=1)

                        return result
                    old_workdays = working_dates(old_start, old_end)
                    new_workdays = working_dates(start, end)

                    date_mapping = dict(zip(old_workdays, new_workdays))

                    overrides = list(
                        DailyPlanDateCapacity.objects.select_for_update().filter(plan=plan))

                    for obj in overrides:
                        old_date = obj.plan_date

                        if old_date not in date_mapping:
                            if obj.capacity_int != 0:
                                raise ValueError(f'{obj.group_text} {old_date} '
                                                 '沒有對應的新工作日')
                            continue

                        new_date = date_mapping[old_date]

                        old_hours = get_factory_hours(old_date, calendar_map)
                        new_hours = get_factory_hours(new_date, calendar_map)

                        if old_hours > 0:
                            hourly_rate = (Decimal(obj.capacity_int) / old_hours)
                        else:
                            hourly_rate = normalized[obj.group_text]

                        new_qty = int(
                            (hourly_rate * new_hours).to_integral_value(rounding=ROUND_FLOOR))

                        new_overrides.append(
                            DailyPlanDateCapacity(plan=plan, group_text=obj.group_text,
                                plan_date=new_date, capacity_int=new_qty, ))

                # START DATE 改變，一律清空所有每日 PLAN 數量
                DailyPlanAllocation.objects.filter(item__plan=plan).delete()

                # 解除 LOCK
                DailyPlanItem.objects.filter(plan=plan, locked=True).update(locked=False)

                # 無論 Checkbox 是否勾選，都先刪除所有舊 Override
                DailyPlanDateCapacity.objects.filter(plan=plan).delete()

                # 只有未勾選時，才建立搬移後的 Override
                if not clear_manual_capacity and new_overrides:
                    DailyPlanDateCapacity.objects.bulk_create(new_overrides, batch_size=1000, )

            else:

                # START DATE 沒有改變
                # 保留原本 END DATE 調整邏輯
                outside = DailyPlanAllocation.objects.filter(
                    item__plan=plan
                ).filter(
                    Q(plan_date__lt=start) |
                    Q(plan_date__gt=end)
                )

                if outside.filter(
                    Q(is_manual=True) |
                    Q(item__locked=True)
                ).exists():
                    raise ValueError(
                        '日期範圍外有 MANUAL / LOCK 數量'
                    )

                outside.delete()

                if clear_manual_capacity:
                    # 清除所有手動每日產能
                    DailyPlanDateCapacity.objects.filter(plan=plan).delete()
                else:
                    # 只清除超出日期範圍的 Override
                    DailyPlanDateCapacity.objects.filter(plan=plan).filter(
                        Q(plan_date__lt=start) | Q(plan_date__gt=end)).delete()

            # 10. 儲存 PLAN 設定
            plan.name = name
            plan.start_date = start
            plan.end_date = end

            plan.save(update_fields=[
                'name',
                'start_date',
                'end_date',
                'updated_at',
            ])

            # 11. 儲存 GROUP PCS/HOUR
            for group, qty in normalized.items():
                DailyPlanGroupCapacity.objects.update_or_create(
                    plan=plan,
                    group_text=group,
                    defaults={
                        'capacity_per_hour': qty
                    }
                )

            # 12. START 改變後不重新排程
            if shifting:
                schedule = {
                    'cleared': True,
                    'shifted_days': delta.days,
                    'moved_overrides': len(new_overrides),
                }
            else:
                schedule = DailyPlanScheduler.reschedule(
                    plan.id
                )

            return {
                'plan_id': plan.id,
                'start_date': start.isoformat(),
                'end_date': end.isoformat(),
                'shifted_days': delta.days,
                'schedule': schedule,
            }

    return _run(request, save)
@login_required
@require_POST
def dailyplan_move_item(request):
    def move(data):
        plan_id = int(data['plan_id'])
        item_id = int(data['item_id'])
        direction = data['direction']

        if direction not in ('UP', 'DOWN'):
            raise ValueError('無效移動方向')

        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(pk=plan_id)

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改')


            items = list(
                DailyPlanItem.objects.select_for_update().filter(plan=plan).order_by('sort_order',
                                                                                     'id'))

            target = next((x for x in items if x.pk == item_id), None)

            if target is None:
                raise ValueError('找不到排程明細')

            # 只允許同一 GROUP 內調整順序
            group_items = [x for x in items if x.group_text == target.group_text]

            index = next(i for i, x in enumerate(group_items) if x.pk == item_id)

            new_index = index + (-1 if direction == 'UP' else 1)

            if new_index < 0 or new_index >= len(group_items):
                return {'moved': False}

            group_items[index], group_items[new_index] = (group_items[new_index],
                                                          group_items[index])

            # 重新編號，避免 sort_order 重複
            for order, item in enumerate(group_items, start=1):
                item.sort_order = order

            DailyPlanItem.objects.bulk_update(group_items, ['sort_order'], batch_size=1000)

            return {'moved': True, 'group_text': target.group_text, 'item_id': item_id}
    return _run(request, move)
@login_required
@require_POST
def dailyplan_reorder_items(request):
    def reorder(data):
        plan_id = int(data['plan_id'])
        actual_group_text = str(data.get('actual_group_text') or '').strip()

        if not actual_group_text:
            raise ValueError('缺少 Actual GROUP，請重新整理頁面')
        item_ids = data['item_ids']

        if not isinstance(item_ids, list):
            raise ValueError('item_ids 必須是陣列')

        ids = [int(x) for x in item_ids]

        if len(ids) != len(set(ids)):
            raise ValueError('排序資料存在重複 ID')

        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(pk=plan_id)

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改')



            items = list(DailyPlanItem.objects.select_for_update().filter(plan=plan,
                actual_group_text=actual_group_text))

            item_map = {x.id: x for x in items}

            # 必須包含該 GROUP 全部明細
            if set(ids) != set(item_map):
                raise ValueError('排序資料不完整，請重新整理')

            for order, item_id in enumerate(ids, start=1):
                item_map[item_id].sort_order = order

            DailyPlanItem.objects.bulk_update(items, ['sort_order'], batch_size=1000)

        return {'saved': True, 'actual_group_text': actual_group_text, 'count': len(ids)}
    return _run(request, reorder)
@login_required
@require_POST
def dailyplan_delete(request):
    def delete(data):
        plan_id = int(data['plan_id'])

        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(pk=plan_id)

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 計劃可以刪除')

            # ChangeLog 使用 PROTECT，先明確刪除紀錄
            DailyPlanChangeLog.objects.filter(plan=plan).delete()

            # Item / Allocation / Source / 專屬產能
            # 由 CASCADE 自動刪除
            plan.delete()

            return {'deleted': True, 'plan_id': plan_id, }
    return _run(request, delete)
@login_required
@require_POST
def dailyplan_confirm(request):
    def confirm(data):
        plan_id = int(data['plan_id'])
        accept_unplanned = data.get('accept_unplanned', False)

        if type(accept_unplanned) is not bool:
            raise ValueError('確認參數格式錯誤')

        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(pk=plan_id)
            # CONFIRMED → DRAFT
            if data.get('action') == 'return_draft':
                if plan.status != DailyPlan.Status.CONFIRMED:
                    raise ValueError('只有 CONFIRMED PLAN 可以返回 DRAFT')

                pmp_plan = PMPPlan.objects.filter(source_plan_id=plan.pk).first()

                if pmp_plan:
                    raise ValueError(f'警告：此 DAILY PLAN 已建立 PMP PLAN「{pmp_plan.name}」，'
                                     '不允許返回 DRAFT。請先處理相關 PMP PLAN。')

                plan.status = DailyPlan.Status.DRAFT
                plan.save(update_fields=['status', 'updated_at'])

                return {'plan_id': plan.id, 'status': plan.status, 'returned_to_draft': True, }
            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 計劃可以 Confirm')

            items = list(
                DailyPlanItem.objects.filter(plan=plan).values('id', 'actual_group_text', 'planqty_int'))

            if not items:
                raise ValueError('計劃沒有明細，不能 Confirm')

            groups = {x['actual_group_text'] for x in items}
            conflicts = DailyPlanItem.objects.filter(
    actual_group_text__in=groups,
    plan__status=DailyPlan.Status.CONFIRMED,
    plan__start_date__lte=plan.end_date,
    plan__end_date__gte=plan.start_date,
).exclude(
                plan_id=plan.pk).values_list('actual_group_text', flat=True).distinct()

            if conflicts.exists():
                raise ValueError(
                    'Confirm 失敗：其他已確認 PLAN 日期重疊：' + ', '.join(sorted(conflicts)))
            capacities = {x.group_text: x.capacity_int for x in
                DailyPlanGroupCapacity.objects.filter(plan=plan, group_text__in=groups, )}

            if groups - capacities.keys():
                raise ValueError('有 GROUP 尚未設定預設產能')

            overrides = {(x.group_text, x.plan_date): x.capacity_int for x in
                DailyPlanDateCapacity.objects.filter(plan=plan, group_text__in=groups,
                    plan_date__gte=plan.start_date, plan_date__lte=plan.end_date, )}

            allocations = list(DailyPlanAllocation.objects.filter(item__plan=plan).values('item_id',
                'item__actual_group_text', 'plan_date', 'qty_int', ))

            item_totals = defaultdict(int)
            day_totals = defaultdict(int)

            for row in allocations:
                day = row['plan_date']
                group = row['item__actual_group_text']

                if day < plan.start_date or day > plan.end_date:
                    raise ValueError(f'{group} {day} 存在無效日期的排程數量')

                item_totals[row['item_id']] += row['qty_int']
                day_totals[(group, day)] += row['qty_int']

            total_plan = 0
            total_allocated = 0

            for item in items:
                qty = item_totals[item['id']]
                planned = item['planqty_int']

                if qty > planned:
                    raise ValueError(f"ITEM {item['id']} 已安排數量超過排程數量")

                total_plan += planned
                total_allocated += qty

            for (group, day), used in day_totals.items():
                limit = get_daily_capacity(plan, group, day)

            unplanned = total_plan - total_allocated

            if unplanned > 0 and not accept_unplanned:
                return {'confirmed': False, 'warning': True, 'plan_id': plan.id,
                    'total_plan': total_plan, 'total_allocated': total_allocated,
                    'unplanned_qty': unplanned, }

            plan.status = DailyPlan.Status.CONFIRMED
            plan.save(update_fields=['status', 'updated_at'])

            return {'confirmed': True, 'warning': False, 'plan_id': plan.id, 'status': plan.status,
                'total_plan': total_plan, 'total_allocated': total_allocated,
                'unplanned_qty': unplanned, }
    return _run(request, confirm)
@login_required
@require_POST
def dailyplan_clear(request):
    def clear(data):
        plan_id = int(data['plan_id'])

        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(pk=plan_id)

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 計劃可以清零')

            # 只清除未人工修改、且 ITEM 未鎖定的安排
            qs = DailyPlanAllocation.objects.filter(item__plan=plan, is_manual=False,
                item__locked=False, )

            cleared_qty = (qs.aggregate(total=Sum('qty_int'))['total'] or 0)

            cleared_cells = qs.count()

            # 刪除非鎖定的安排資料，Matrix 會將缺少的日期顯示為 0
            qs.delete()

            return {'cleared_cells': cleared_cells, 'cleared_qty': cleared_qty, }
    return _run(request, clear)

@login_required
@require_GET
def dailyplan_report(request):
    return render(
        request,
        'weekplan/dailyplan_report.html',
    )
@login_required
@require_GET
def dailyplan_report_data(request):

    # 1. 先處理 FACTORY 下拉選單
    # 不需要傳入日期
    mode = request.GET.get('mode')

    if mode == 'factories':
        factories = list(
            Group.objects.filter(catolog_text='WORKLINE').exclude(dept_text__isnull=True).exclude(dept_text='').order_by(
                'dept_text').values_list('dept_text', flat=True).distinct())

        return JsonResponse({'success': True, 'data': factories, })

    if mode == 'groups':
        factory = request.GET.get('factory', '').strip()

        qs = Group.objects.filter(catolog_text='WORKLINE').all()

        if factory:
            qs = qs.filter(dept_text=factory)

        groups = list(qs.order_by('name').values_list('name', flat=True).distinct())

        return JsonResponse({'success': True, 'data': groups, })

    # 2. 一般報表查詢才需要日期
    factory = request.GET.get('factory', '').strip()
    group_text = request.GET.get('group_text', '').strip()
    start = parse_date(
        request.GET.get('start_date', '')
    )

    end = parse_date(
        request.GET.get('end_date', '')
    )

    include_draft = (
        request.GET.get('include_draft', '').lower()
        in ('true', '1', 'yes')
    )

    if not start or not end or start > end:
        return JsonResponse({
            'success': False,
            'error': '日期範圍不正確',
        }, status=400)

    if (end - start).days > 366:
        return JsonResponse({
            'success': False,
            'error': '查詢範圍不可超過一年',
        }, status=400)

    # 取得 Factory 清單
    if request.GET.get('mode') == 'factories':
        factories = list(
            Group.objects.filter(catolog_text='WORKLINE').exclude(dept_text='')
            .order_by('dept_text')
            .values_list('dept_text', flat=True)
            .distinct()
        )

        return JsonResponse({
            'success': True,
            'data': factories,
        })

    # 1. 取得 Factory 對應的 GROUP
    if factory:
        group_names = list(
            Group.objects.filter(
                dept_text=factory,catolog_text='WORKLINE'
            ).values_list('name', flat=True)
        )
    else:
        group_names = None

    print(f'group names: {group_names}')
    # 2. PLAN STATUS
    statuses = [DailyPlan.Status.CONFIRMED]

    if include_draft:
        statuses.append(DailyPlan.Status.DRAFT)

    # 3. 查詢 PLAN Item
    items_qs = DailyPlanItem.objects.filter(
        plan__status__in=statuses,
        plan__start_date__lte=end,
        plan__end_date__gte=start,
    ).select_related('plan')

    if group_names is not None:
        items_qs = items_qs.filter(group_text__in=group_names)

    if group_text:
        items_qs = items_qs.filter(group_text=group_text)
    items = list(items_qs.order_by('plan_id', 'sort_order', 'id', ))

    if not items:
        return JsonResponse({'success': True, 'data': [], 'work_dates': [], })

    item_ids = [item.id for item in items]
    wd_numbers = {item.work_order_no for item in items}
    mpo_numbers = {item.mpo_text for item in items}

    # 4. WORK_ORDER：BUY、PC QTY
    wd_rows = (
        work_order.objects
        .filter(work_order_no__in=wd_numbers)
        .values('work_order_no')
        .annotate(
            pc_qty=Sum('orderqty_int'),
            buy_text=Min('buy_text'),
        )
    )

    wd_map = {
        row['work_order_no']: row
        for row in wd_rows
    }

    # 5. PO_erp：同一 MPO 取最大加工類型
    proctype_map = {
        row['mpo_text']: row['proctype']
        for row in (
            PO_erp.objects
            .filter(mpo_text__in=mpo_numbers)
            .values('mpo_text')
            .annotate(proctype=Max('proctype_text'))
        )
    }

    # 6. 日期範圍內 Allocation
    allocations = (
        DailyPlanAllocation.objects
        .filter(
            item_id__in=item_ids,
            plan_date__range=(start, end),
        )
        .values(
            'item_id',
            'plan_date',
        )
        .annotate(qty=Sum('qty_int'))
    )

    allocation_map = defaultdict(int)

    for a in allocations:
        allocation_map[
            (a['item_id'], a['plan_date'])
        ] += a['qty'] or 0

    # 7. 報表分組
    # 7. 報表分組：同一 PLAN + WD + MPO + COL + 日期
    report_map = {}

    for item in items:
        wd_info = wd_map.get(item.work_order_no, {})

        day = start

        while day <= end:
            qty = allocation_map.get((item.id, day), 0)

            if qty > 0:
                key = (item.plan_id, item.work_order_no, item.mpo_text, item.col_text, item.ftystyle_text,item.Similar_text,day,)

                if key not in report_map:
                    report_map[key] = {'plan_id': item.plan_id, 'plan_name': item.plan.name,
                        'status': item.plan.status, 'group_text': item.group_text,
                        'wd': item.work_order_no, 'buy': wd_info.get('buy_text') or '',
                        'style': item.style_text, 'ftystyle_text': item.ftystyle_text or '','Similar_text': item.Similar_text or '','pc_qty': wd_info.get('pc_qty') or 0,
                        'mpo': item.mpo_text, 'col': item.col_text, 'size': '',
                        'proctype': (proctype_map.get(item.mpo_text) or ''), 'dates': {},
                                       '_sizes': {}, '_date': day, '_sort_order': item.sort_order, }

                row = report_map[key]
                row['_sort_order'] = min(row['_sort_order'], item.sort_order)
                size = item.size_text or ''

                if size not in row['_sizes']:
                    row['_sizes'][size] = {'qty': 0, 'sn': item.size_sn, }

                row['_sizes'][size]['qty'] += qty

                date_key = day.isoformat()
                row['dates'][date_key] = (row['dates'].get(date_key, 0) + qty)

            day += timedelta(days=1)

    rows = list(report_map.values())

    for row in rows:
        sizes_sorted = sorted(row['_sizes'].items(), key=lambda x: (x[1]['sn'], x[0]))

        row['size'] = ','.join(
            f'{size}/{info["qty"]}' for size, info in sizes_sorted if info['qty'] > 0)

        row.pop('_sizes', None)

    rows.sort(
        key=lambda r: ( r['group_text'], r['_date'],r['plan_name'], r['wd'], r['mpo'], r['col'],))

    for row in rows:
        row.pop('_date', None)
        row.pop('_sort_order', None)
    # 收集實際有安排生產數量的日期
    work_dates = sorted({day.isoformat() for (_, day), qty in allocation_map.items() if qty > 0})
    return JsonResponse({'success': True, 'data': rows, 'work_dates': work_dates, })
