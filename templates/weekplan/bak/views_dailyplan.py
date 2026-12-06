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

from .models.models_pki01 import work_order, PO_erp, sizes
from datetime import date
from .models.models_daily_production import (
    DailyPlan, DailyPlanItem, DailyPlanItemSource,
    DailyPlanCapacity,
    DailyPlanGroupCapacity, DailyPlanDateCapacity,
    DailyPlanAllocation, DailyPlanChangeLog,
)

# Daily production scheduling engine (merged from scheduler.py)
from datetime import timedelta
from django.db.models import Q, Sum, Count, Min



class DailyPlanScheduler:
    @staticmethod
    def _dates(plan):
        day = plan.start_date
        while day <= plan.end_date:
            if day.weekday() != 6:
                yield day
            day += timedelta(days=1)
    @staticmethod
    def _ordered(items, mode):
        if mode == DailyPlan.SortMode.MANUAL:
            return sorted(items, key=lambda x: (x.sort_order, x.pk))

        if mode == DailyPlan.SortMode.COL_SIZE:
            return sorted(items,
                key=lambda x: (x.col_text or '', x.size_sn, x.size_text or '', x.sort_order, x.pk))

        return sorted(items,
            key=lambda x: (x.crd_date is None, x.crd_date or date.max, x.col_text or '', x.size_sn,
                           x.size_text or '', x.sort_order, x.pk))

    @classmethod
    def generate(cls, plan_id):
        return cls.reschedule(plan_id)

    @classmethod
    def reschedule(cls, plan_id):
        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改')
            if plan.start_date > plan.end_date:
                raise ValueError('開始日期不能晚於結束日期')

            items = list(DailyPlanItem.objects.select_for_update().filter(plan=plan))
            groups = sorted({i.group_text for i in items})
            if len(groups) != 1:
                raise ValueError('一個 PLAN 只能包含一個 GROUP。'
                                 f'目前選取了 {len(groups)} 個 GROUP：' + ', '.join(groups))
            dates = list(cls._dates(plan))
            if not items:
                return {'allocated_qty': 0, 'unscheduled_qty': 0, 'groups': {}}

            capacities = {c.group_text: c for c in
                DailyPlanGroupCapacity.objects.select_for_update().filter(plan=plan,
                    group_text__in=groups, )}

            missing = set(groups) - set(capacities)
            if missing:
                raise ValueError('尚未設定 GROUP 產能: ' + ', '.join(sorted(missing)))

            # 禁止同一 GROUP 的有效批次日期範圍重疊
            overlaps = DailyPlanItem.objects.filter(
                group_text__in=groups,
                plan__status__in=[DailyPlan.Status.DRAFT, DailyPlan.Status.CONFIRMED],
                plan__start_date__lte=plan.end_date,
                plan__end_date__gte=plan.start_date,
            ).exclude(plan_id=plan.pk).values_list('group_text', flat=True).distinct()
            if overlaps.exists():
                raise ValueError(f'其他有效批次日期重疊: {", ".join(sorted(overlaps))}')

            overrides = {(c.group_text, c.plan_date): c.capacity_int for c in
                DailyPlanDateCapacity.objects.filter(plan=plan, group_text__in=groups,
                    plan_date__gte=plan.start_date, plan_date__lte=plan.end_date, )}

            available = {
                (g, d): overrides.get((g, d), capacities[g].capacity_int)
                for g in groups for d in dates
            }

            allocations = list(DailyPlanAllocation.objects.select_for_update().filter(
                item__plan=plan
            ).select_related('item'))
            by_item = defaultdict(list)
            for a in allocations:
                by_item[a.item_id].append(a)
                if a.is_manual or a.item.locked:
                    if a.plan_date not in dates:
                        raise ValueError('鎖定數量位於排程日期之外或星期日')
                    available[(a.item.group_text, a.plan_date)] -= a.qty_int

            for (g, d), remaining in available.items():
                if remaining < 0:
                    raise ValueError(f'{g} {d} 的人工鎖定數量超過產能')

            for item in items:
                fixed = sum(a.qty_int for a in by_item[item.pk]
                            if a.is_manual or item.locked)
                if fixed > item.planqty_int:
                    raise ValueError(f'ITEM {item.pk} 鎖定數量超過排程數量')

            # 驗證完成後才清除非人工且非整筆鎖定的舊分配
            delete_ids = [a.pk for a in allocations if not a.is_manual and not a.item.locked]
            if delete_ids:
                DailyPlanAllocation.objects.filter(pk__in=delete_ids).delete()

            new_rows = []
            result = {}
            for group in groups:
                group_items = cls._ordered(
                    [i for i in items if i.group_text == group], plan.sort_mode
                )
                unscheduled = 0
                allocated = 0
                for item in group_items:
                    fixed = sum(a.qty_int for a in by_item[item.pk]
                                if a.is_manual or item.locked)
                    needed = item.planqty_int - fixed
                    if item.locked:
                        unscheduled += needed
                        continue
                    for day in dates:
                        if needed <= 0:
                            break
                        # 若該日有人工記錄，不覆蓋該儲存格
                        if any(a.is_manual and a.plan_date == day
                               for a in by_item[item.pk]):
                            continue
                        qty = min(needed, available[(group, day)])
                        if qty:
                            new_rows.append(DailyPlanAllocation(
                                item=item, plan_date=day, qty_int=qty,
                                is_manual=False
                            ))
                            available[(group, day)] -= qty
                            needed -= qty
                            allocated += qty
                    unscheduled += needed
                result[group] = {
                    'new_allocated_qty': allocated,
                    'unscheduled_qty': unscheduled,
                }

            DailyPlanAllocation.objects.bulk_create(new_rows, batch_size=1000)
            return {
                'allocated_qty': sum(x['new_allocated_qty'] for x in result.values()),
                'unscheduled_qty': sum(x['unscheduled_qty'] for x in result.values()),
                'groups': result,
            }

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
            if not plan.start_date <= plan_date <= plan.end_date or plan_date.weekday() == 6:
                raise ValueError('日期不在有效排程範圍，或為星期日')
            cap = DailyPlanGroupCapacity.objects.select_for_update().get(plan=plan,
                group_text=item.group_text, )

            override = DailyPlanDateCapacity.objects.filter(plan=plan, group_text=item.group_text,
                plan_date=plan_date, ).first()
            limit = override.capacity_int if override else cap.capacity_int
            allocation, _ = DailyPlanAllocation.objects.select_for_update().get_or_create(
                item=item, plan_date=plan_date,
                defaults={'qty_int': 0, 'is_manual': True},
            )
            old_qty = allocation.qty_int
            total_day = sum(DailyPlanAllocation.objects.filter(
                item__plan=plan, item__group_text=item.group_text,
                plan_date=plan_date
            ).values_list('qty_int', flat=True))
            if total_day - old_qty + qty > limit:
                raise ValueError(f'每日產能不可超過 {limit} PCS')
            total_item = sum(DailyPlanAllocation.objects.filter(
                item=item
            ).values_list('qty_int', flat=True))
            if total_item - old_qty + qty > item.planqty_int:
                raise ValueError('超過 ITEM 排程總數')
            allocation.qty_int = qty
            allocation.is_manual = True
            allocation.save(update_fields=['qty_int', 'is_manual', 'updated_at'])
            DailyPlanChangeLog.objects.create(
                plan=plan, item_id_snapshot=item.pk,
                allocation_id_snapshot=allocation.pk,
                plan_date=plan_date, action='EDIT_QTY',
                old_qty=old_qty, new_qty=qty, changed_by=changed_by,
            )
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
            allocation = DailyPlanAllocation.objects.select_for_update().filter(
                item=item, plan_date=plan_date
            ).first()
            if not allocation:
                return {'unlocked': False}
            allocation.is_manual = False
            allocation.save(update_fields=['is_manual', 'updated_at'])
            DailyPlanChangeLog.objects.create(
                plan=plan, item_id_snapshot=item.pk,
                allocation_id_snapshot=allocation.pk,
                plan_date=plan_date, action='UNLOCK',
                old_qty=allocation.qty_int, new_qty=allocation.qty_int,
            )
            return {'unlocked': True}


GROUP_FIELDS = (
    'work_order_no', 'group_text', 'mpo_text',
    'cpo_text', 'col_text', 'size_text',
)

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
        PO_erp.objects.filter(
            mpo_text__in=mpo_list,
            cpo_text__in=cpo_list,
            col_text__in=col_list,
            pocrd_date__isnull=False,
        )
        .values('mpo_text', 'cpo_text', 'col_text')
        .annotate(crd=Min('pocrd_date'))
    )

    for p in po_rows:
        key = (
            p['mpo_text'],
            p['cpo_text'],
            p['col_text']
        )
        crd_map[key] = p['crd']

    # 3. 回填
    for r in rows:
        size_key = str(r['size_text'] or '').strip()

        crd_key = (
            r['mpo_text'],
            r['cpo_text'],
            r['col_text']
        )

        r['size_sn'] = size_map.get(size_key, 9999)
        r['crd_date'] = crd_map.get(crd_key)

    return rows
def get_work_order_data(work_order_nos):
    if not work_order_nos:
        raise ValueError('請選擇至少一張 WD')
    qs = work_order.objects.filter(work_order_no__in=work_order_nos).values(
        'id', *GROUP_FIELDS, 'style_text', 'customer_text', 'orderqty_int'
    ).order_by('id')
    grouped = {}
    for row in qs.iterator(chunk_size=2000):
        key = tuple(row[field] for field in GROUP_FIELDS)
        qty = int(row['orderqty_int'] or 0)
        if qty < 0:
            raise ValueError(f"WORK_ORDER ID {row['id']} 數量小於零")
        if key not in grouped:
            grouped[key] = {
                **{field: row[field] for field in GROUP_FIELDS},
                'style_text': row['style_text'],
                'customer_text': row['customer_text'],
                'orderqty_int': 0, 'sources': [],
            }
        target = grouped[key]
        if (target['style_text'] != row['style_text'] or
                target['customer_text'] != row['customer_text']):
            raise ValueError(f'合併鍵對應不同 STYLE/CUSTOMER: {key}')
        target['orderqty_int'] += qty
        target['sources'].append({
            'work_order_id': row['id'], 'source_qty_int': qty
        })
    return list(grouped.values())


@transaction.atomic
def import_work_orders(plan_id, work_order_nos):
    plan = DailyPlan.objects.select_for_update().get(pk=plan_id)
    if plan.status != DailyPlan.Status.DRAFT:
        raise ValueError('只有 DRAFT 可以匯入')
    if plan.items.exists():
        raise ValueError('排程已有明細，請使用後續同步功能')
    rows = get_work_order_data(work_order_nos)

    if not rows:
        return {'created': 0, 'sources': 0}
    groups = {r['group_text'] for r in rows}

    if len(groups) != 1:
        raise ValueError('一個 PLAN 只能匯入同一個 GROUP 的 WORK_ORDER')

    existing_groups = set(
        DailyPlanItem.objects.filter(plan=plan).values_list('group_text', flat=True).distinct())

    if existing_groups and existing_groups != groups:
        raise ValueError('匯入的 GROUP 與原 PLAN 不一致')
    
    rows = fill_plan_sort_fields(rows)
    items = [DailyPlanItem(plan=plan, style_text=r['style_text'], orderqty_int=r['orderqty_int'],
        planqty_int=r['orderqty_int'], crd_date=r['crd_date'], size_sn=r['size_sn'],
        sort_order=index, **{field: r[field] for field in GROUP_FIELDS}) for index, r in
        enumerate(rows, start=1)]
    DailyPlanItem.objects.bulk_create(items, batch_size=1000)
    ids = {
        tuple(getattr(i, field) for field in GROUP_FIELDS): i.pk
        for i in DailyPlanItem.objects.filter(plan=plan)
    }
    sources = [DailyPlanItemSource(
        item_id=ids[tuple(r[f] for f in GROUP_FIELDS)],
        **source
    ) for r in rows for source in r['sources']]
    DailyPlanItemSource.objects.bulk_create(sources, batch_size=2000)
    return {'created': len(items), 'sources': len(sources)}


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
def dailyplan_generate(request):
    return _run(request, lambda d: DailyPlanScheduler.generate(int(d['plan_id'])))


@login_required
@require_POST
def dailyplan_reschedule(request):
    return _run(request, lambda d: DailyPlanScheduler.reschedule(int(d['plan_id'])))


@login_required
@require_POST
def dailyplan_update_cell(request):
    return _run(request, lambda d: DailyPlanScheduler.update_cell(
        int(d['item_id']), d['plan_date'], d['qty'],
        request.user.get_username()
    ))


@login_required
@require_POST
def dailyplan_unlock_cell(request):
    return _run(request, lambda d: DailyPlanScheduler.unlock_cell(
        int(d['item_id']), d['plan_date']
    ))


@login_required
@require_GET
def dailyplan_home(request):
    return render(request, 'weekplan/dailyplan.html')


@login_required
@require_GET
def dailyplan_plans(request):
    rows = list(DailyPlan.objects.order_by('-id').values(
        'id', 'name', 'start_date', 'end_date', 'sort_mode', 'status')[:100])
    return JsonResponse({'success': True, 'data': rows})


@login_required
@require_GET
def dailyplan_matrix(request):
    try:
        plan = DailyPlan.objects.get(pk=int(request.GET['plan_id']))
        items = list(DailyPlanItem.objects.filter(plan=plan).order_by(
            'group_text', 'sort_order', 'id').values(
            'id', 'work_order_no', 'style_text', 'group_text', 'mpo_text',
            'cpo_text', 'col_text', 'size_text', 'planqty_int',
            'orderqty_int', 'crd_date', 'sort_order'))
        alloc = defaultdict(dict)
        for a in DailyPlanAllocation.objects.filter(item__plan=plan).values(
            'item_id', 'plan_date', 'qty_int', 'is_manual'):
            alloc[a['item_id']][a['plan_date'].isoformat()] = {
                'qty': a['qty_int'], 'manual': a['is_manual']}
        groups = sorted({i['group_text'] for i in items})
        capacities = {c.group_text: c.capacity_int for c in
            DailyPlanGroupCapacity.objects.filter(plan=plan, group_text__in=groups, )}

        overrides = defaultdict(dict)

        for c in DailyPlanDateCapacity.objects.filter(plan=plan, group_text__in=groups,
                plan_date__gte=plan.start_date, plan_date__lte=plan.end_date, ):
            overrides[c.group_text][c.plan_date.isoformat()] = c.capacity_int
        for item in items:
            item['allocations'] = alloc[item['id']]
        return JsonResponse({'success': True, 'data': {
            'plan': {'id': plan.id, 'name': plan.name,
                     'start_date': plan.start_date.isoformat(),
                     'end_date': plan.end_date.isoformat(),
                     'sort_mode': plan.sort_mode, 'status': plan.status},
            'items': items, 'capacities': capacities, 'overrides': overrides}})
    except (ValueError, KeyError, DailyPlan.DoesNotExist) as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=400)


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
    """Search WD summaries; no mutations to work_order."""
    keyword = request.GET.get('keyword', '').strip()
    group = request.GET.get('group', '').strip()
    qs = work_order.objects.all()
    if keyword:
        qs = qs.filter(Q(work_order_no__icontains=keyword) |
                       Q(style_text__icontains=keyword) |
                       Q(mpo_text__icontains=keyword) |
                       Q(cpo_text__icontains=keyword))
    if group:
        qs = qs.filter(group_text=group)
    rows = list(qs.values('work_order_no').annotate(
        qty=Sum('orderqty_int'), source_count=Count('id'),
        first_style=Min('style_text'), groups_count=Count('group_text', distinct=True),
        size_count=Count('size_text', distinct=True)
    ).order_by('work_order_no')[:200])
    return JsonResponse({'success': True, 'data': rows})


@login_required
@require_POST
def dailyplan_preview(request):
    def preview(data):
        nos = data.get('work_order_nos', [])
        if not isinstance(nos, list) or not nos or len(nos) > 200:
            raise ValueError('請選擇 1 至 200 張 WD')
        rows = get_work_order_data(nos)
        if not rows:
            raise ValueError('查無 WORK_ORDER 明細')
        return {'items': [{**{f:r[f] for f in GROUP_FIELDS},
                           'style_text':r['style_text'],
                           'orderqty_int':r['orderqty_int'],
                           'source_count':len(r['sources'])} for r in rows],
                'item_count':len(rows), 'source_count':sum(len(r['sources']) for r in rows),
                'total_qty':sum(r['orderqty_int'] for r in rows),
                'groups':sorted({r['group_text'] for r in rows})}
    return _run(request, preview)


@login_required
@require_POST
def dailyplan_create_import(request):
    def create(data):
        name = str(data.get('name', '')).strip()
        start = parse_date(str(data.get('start_date', '')))
        end = parse_date(str(data.get('end_date', '')))
        nos = data.get('work_order_nos', [])
        capacity = data.get('capacity', 500)
        mode = data.get('sort_mode', DailyPlan.SortMode.CRD_COL_SIZE)
        if not name or len(name) > 100:
            raise ValueError('請輸入有效的排程名稱')
        if not start or not end or start > end or (end-start).days > 365:
            raise ValueError('日期範圍無效或超過一年')
        if not isinstance(nos, list) or not nos or len(nos) > 200:
            raise ValueError('請選擇 1 至 200 張 WD')
        if type(capacity) is not int or capacity < 0:
            raise ValueError('產能必須為非負整數')
        if mode not in DailyPlan.SortMode.values:
            raise ValueError('排序方式無效')
        with transaction.atomic():
            # Lock existing group capacity rows to serialize new plans for the same GROUP.
            rows = get_work_order_data(nos)
            if not rows:
                raise ValueError('查無 WORK_ORDER 明細')
            groups = sorted({r['group_text'] for r in rows})
            for g in groups:
                DailyPlanCapacity.objects.get_or_create(
                    group_text=g, defaults={'capacity_int': capacity})
            list(DailyPlanCapacity.objects.select_for_update().filter(group_text__in=groups))
            conflicts = DailyPlanItem.objects.filter(
                group_text__in=groups,
                plan__status__in=[DailyPlan.Status.DRAFT, DailyPlan.Status.CONFIRMED],
                plan__start_date__lte=end, plan__end_date__gte=start
            ).values_list('group_text', flat=True).distinct()
            if conflicts.exists():
                raise ValueError('已有重疊日期的有效 GROUP 排程：' + ', '.join(conflicts))
            plan = DailyPlan.objects.create(name=name, start_date=start,
                                             end_date=end, sort_mode=mode)
            DailyPlanGroupCapacity.objects.bulk_create(
                [DailyPlanGroupCapacity(plan=plan, group_text=g, capacity_int=capacity, ) for g in
                    groups])
            imported = import_work_orders(plan.id, nos)
            return {'plan_id':plan.id, **imported,
                    'groups':groups, 'capacity_note': '已建立目前計劃專屬 GROUP 產能'}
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
            plan = DailyPlan.objects.select_for_update().get(
                pk=plan_id
            )

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改產能')

            if not plan.start_date <= plan_date <= plan.end_date:
                raise ValueError('日期不在排程範圍')

            if plan_date.weekday() == 6:
                raise ValueError('星期日不可安排產能')

            if not DailyPlanItem.objects.filter(
                plan=plan,
                group_text=group_text
            ).exists():
                raise ValueError('GROUP 不屬於目前排程')



            used = (
                DailyPlanAllocation.objects.filter(
                    item__plan=plan,
                    item__group_text=group_text,
                    plan_date=plan_date
                ).aggregate(total=Sum('qty_int'))['total'] or 0
            )

            if capacity < used:
                raise ValueError(
                    f'當天已安排 {used} PCS，'
                    f'產能不可低於已安排數量'
                )

            DailyPlanDateCapacity.objects.update_or_create(plan=plan, group_text=group_text,
                plan_date=plan_date, defaults={'capacity_int': capacity})

            return {
                'group_text': group_text,
                'plan_date': plan_date.isoformat(),
                'capacity': capacity,
                'used': used,
                'remaining': capacity - used
            }

    return _run(request, save)
@login_required
@require_POST
def dailyplan_update_settings(request):

    def save(data):
        plan_id = int(data['plan_id'])
        name = str(data.get('name', '')).strip()
        start = parse_date(str(data.get('start_date', '')))
        end = parse_date(str(data.get('end_date', '')))
        capacities = data.get('capacities', {})

        if not name or len(name) > 100:
            raise ValueError('計劃名稱不可為空或超過100字')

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

            groups = set(
                DailyPlanItem.objects.filter(
                    plan=plan
                ).values_list('group_text', flat=True).distinct()
            )

            if set(capacities) != groups:
                raise ValueError('GROUP 產能資料不完整')

            normalized = {}

            for group, qty in capacities.items():
                if type(qty) is not int or qty < 0:
                    raise ValueError(
                        f'{group} 的產能必須是非負整數'
                    )
                normalized[group] = qty

            conflicts = DailyPlanItem.objects.filter(
                group_text__in=groups,
                plan__status__in=[
                    DailyPlan.Status.DRAFT,
                    DailyPlan.Status.CONFIRMED,
                ],
                plan__start_date__lte=end,
                plan__end_date__gte=start,
            ).exclude(
                plan=plan
            ).values_list(
                'group_text', flat=True
            ).distinct()

            if conflicts.exists():
                raise ValueError(
                    '其他計劃日期重疊：'
                    + ', '.join(sorted(conflicts))
                )

            # 日期縮短時，禁止移除人工鎖定數量
            outside = DailyPlanAllocation.objects.filter(
                item__plan=plan
            ).filter(
                Q(plan_date__lt=start)
                | Q(plan_date__gt=end)
                | Q(plan_date__week_day=1)
            ).filter(
                Q(is_manual=True) | Q(item__locked=True)
            )

            if outside.exists():
                raise ValueError(
                    '新日期範圍外存在人工鎖定數量，請先解鎖'
                )

            # 只清除日期範圍外的非鎖定分配
            DailyPlanAllocation.objects.filter(
                item__plan=plan
            ).filter(
                Q(plan_date__lt=start)
                | Q(plan_date__gt=end)
                | Q(plan_date__week_day=1)
            ).delete()

            plan.name = name
            plan.start_date = start
            plan.end_date = end
            plan.save(update_fields=[
                'name', 'start_date', 'end_date', 'updated_at'
            ])

            for group, qty in normalized.items():
                DailyPlanGroupCapacity.objects.update_or_create(
                    plan=plan,
                    group_text=group,
                    defaults={'capacity_int': qty},
                )

            # 同一 transaction 內重新排程
            # 若鎖定數量超過新產能，整次修改回滾
            result = DailyPlanScheduler.reschedule(plan.id)

            return {
                'plan_id': plan.id,
                'start_date': start.isoformat(),
                'end_date': end.isoformat(),
                'schedule': result,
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
            plan = DailyPlan.objects.select_for_update().get(
                pk=plan_id
            )

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改')

            if plan.sort_mode != DailyPlan.SortMode.MANUAL:
                raise ValueError('請先選擇 MANUAL SORT')

            items = list(
                DailyPlanItem.objects.select_for_update()
                .filter(plan=plan)
                .order_by('sort_order', 'id')
            )

            target = next(
                (x for x in items if x.pk == item_id),
                None
            )

            if target is None:
                raise ValueError('找不到排程明細')

            # 只允許同一 GROUP 內調整順序
            group_items = [
                x for x in items
                if x.group_text == target.group_text
            ]

            index = next(
                i for i, x in enumerate(group_items)
                if x.pk == item_id
            )

            new_index = index + (-1 if direction == 'UP' else 1)

            if new_index < 0 or new_index >= len(group_items):
                return {'moved': False}

            group_items[index], group_items[new_index] = (
                group_items[new_index],
                group_items[index]
            )

            # 重新編號，避免 sort_order 重複
            for order, item in enumerate(group_items, start=1):
                item.sort_order = order

            DailyPlanItem.objects.bulk_update(
                group_items,
                ['sort_order'],
                batch_size=1000
            )

            return {
                'moved': True,
                'group_text': target.group_text,
                'item_id': item_id
            }

    return _run(request, move)

@login_required
@require_POST
def dailyplan_reorder_items(request):

    def reorder(data):
        plan_id = int(data['plan_id'])
        group_text = str(data['group_text'])
        item_ids = data['item_ids']

        if not isinstance(item_ids, list):
            raise ValueError('item_ids 必須是陣列')

        ids = [int(x) for x in item_ids]

        if len(ids) != len(set(ids)):
            raise ValueError('排序資料存在重複 ID')

        with transaction.atomic():

            plan = DailyPlan.objects.select_for_update().get(
                pk=plan_id
            )

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 排程可以修改')

            if plan.sort_mode != DailyPlan.SortMode.MANUAL:
                raise ValueError('請先選擇 MANUAL SORT')

            items = list(
                DailyPlanItem.objects.select_for_update()
                .filter(
                    plan=plan,
                    group_text=group_text
                )
            )

            item_map = {x.id: x for x in items}

            # 必須包含該 GROUP 全部明細
            if set(ids) != set(item_map):
                raise ValueError('排序資料不完整，請重新整理')

            for order, item_id in enumerate(ids, start=1):
                item_map[item_id].sort_order = order

            DailyPlanItem.objects.bulk_update(
                items,
                ['sort_order'],
                batch_size=1000
            )

        return {
            'saved': True,
            'group_text': group_text,
            'count': len(ids)
        }

    return _run(request, reorder)

@login_required
@require_POST
def dailyplan_delete(request):

    def delete(data):
        plan_id = int(data['plan_id'])

        with transaction.atomic():
            plan = DailyPlan.objects.select_for_update().get(
                pk=plan_id
            )

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 計劃可以刪除')

            # ChangeLog 使用 PROTECT，先明確刪除紀錄
            DailyPlanChangeLog.objects.filter(
                plan=plan
            ).delete()

            # Item / Allocation / Source / 專屬產能
            # 由 CASCADE 自動刪除
            plan.delete()

            return {
                'deleted': True,
                'plan_id': plan_id,
            }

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
            plan = DailyPlan.objects.select_for_update().get(
                pk=plan_id
            )

            if plan.status != DailyPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 計劃可以 Confirm')

            items = list(
                DailyPlanItem.objects.filter(plan=plan)
                .values('id', 'group_text', 'planqty_int')
            )

            if not items:
                raise ValueError('計劃沒有明細，不能 Confirm')

            groups = {x['group_text'] for x in items}

            capacities = {
                x.group_text: x.capacity_int
                for x in DailyPlanGroupCapacity.objects.filter(
                    plan=plan,
                    group_text__in=groups,
                )
            }

            if groups - capacities.keys():
                raise ValueError('有 GROUP 尚未設定預設產能')

            overrides = {
                (x.group_text, x.plan_date): x.capacity_int
                for x in DailyPlanDateCapacity.objects.filter(
                    plan=plan,
                    group_text__in=groups,
                    plan_date__gte=plan.start_date,
                    plan_date__lte=plan.end_date,
                )
            }

            allocations = list(
                DailyPlanAllocation.objects.filter(
                    item__plan=plan
                ).values(
                    'item_id',
                    'item__group_text',
                    'plan_date',
                    'qty_int',
                )
            )

            item_totals = defaultdict(int)
            day_totals = defaultdict(int)

            for row in allocations:
                day = row['plan_date']
                group = row['item__group_text']

                if (
                    day < plan.start_date
                    or day > plan.end_date
                    or day.weekday() == 6
                ):
                    raise ValueError(
                        f'{group} {day} 存在無效日期的排程數量'
                    )

                item_totals[row['item_id']] += row['qty_int']
                day_totals[(group, day)] += row['qty_int']

            total_plan = 0
            total_allocated = 0

            for item in items:
                qty = item_totals[item['id']]
                planned = item['planqty_int']

                if qty > planned:
                    raise ValueError(
                        f"ITEM {item['id']} 已安排數量超過排程數量"
                    )

                total_plan += planned
                total_allocated += qty

            for (group, day), used in day_totals.items():
                limit = overrides.get(
                    (group, day),
                    capacities[group],
                )

                if used > limit:
                    raise ValueError(
                        f'{group} {day} 已安排 {used} PCS，'
                        f'超過產能 {limit} PCS'
                    )

            unplanned = total_plan - total_allocated

            if unplanned > 0 and not accept_unplanned:
                return {
                    'confirmed': False,
                    'warning': True,
                    'plan_id': plan.id,
                    'total_plan': total_plan,
                    'total_allocated': total_allocated,
                    'unplanned_qty': unplanned,
                }

            plan.status = DailyPlan.Status.CONFIRMED
            plan.save(update_fields=[
                'status', 'updated_at'
            ])

            return {
                'confirmed': True,
                'warning': False,
                'plan_id': plan.id,
                'status': plan.status,
                'total_plan': total_plan,
                'total_allocated': total_allocated,
                'unplanned_qty': unplanned,
            }

    return _run(request, confirm)
