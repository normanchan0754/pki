"""PMP phase 1 API: import DailyPlanAllocation, generate process tasks, edit daily allocation.

Requires the PMP models to be imported by pki.models, and the existing
DailyPlanAllocation model to be registered in Django's app registry.
"""
import hashlib
import json
from collections import defaultdict
from datetime import date
from datetime import timedelta
from django.utils import timezone
from django.apps import apps
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST

from .models.models_pmp import (
    PMPPlan, PMPDemand, PMPDemandDetail, PMPDemandDue, PMPProcessTask, PMPDailyAllocation,
    PMPMachineSchedule, PMPMachineDateLock,
)
from .models.models_machines import mc_parts, mc_parts_detail, mc_list
from .models.models_base import FactoryCalendar


def _json(request):
    try:
        return json.loads(request.body or b'{}')
    except (ValueError, UnicodeDecodeError):
        raise ValueError('JSON 格式錯誤')

def _locked_machine_dates(process, machine_dates):
    """Return only exact globally locked (machine, date) pairs."""
    pairs = set(machine_dates)
    if not pairs:
        return set()

    machines = {machine for machine, _ in pairs}
    days = {day for _, day in pairs}

    locked = set(
        PMPMachineDateLock.objects.filter(
            process=process,
            is_locked=True,
            machine_text__in=machines,
            prod_date__in=days,
        ).values_list('machine_text', 'prod_date')
    )
    return locked & pairs


def _assert_schedule_rows_unlocked(rows, process):
    """Reject any proposed row that touches a globally locked machine/date."""
    pairs = {
        (str(row['machine_text']), parse_date(str(row['prod_date'])))
        for row in rows
    }
    pairs.discard((None, None))

    locked = _locked_machine_dates(process, pairs)
    if locked:
        machine, day = sorted(locked)[0]
        raise ValueError(
            f'{machine} {day} 已被全局鎖定，不可新增或修改該日排程'
        )
def _error(exc):
    return JsonResponse({'ok': False, 'error': str(exc)}, status=400)


def _source_model():
    # Resolve dynamically: does not assume the file containing DailyPlanAllocation.
    matches = [m for m in apps.get_models() if m.__name__ == 'DailyPlanAllocation']
    if len(matches) != 1:
        raise ValueError('找不到唯一的 DailyPlanAllocation Model，請檢查 models 匯入')
    return matches[0]


# PMP currently uses PKI until PMPPlan has a factory field.
PMP_FACTORY = 'PKI'


def _calendar_minutes(day, factory=PMP_FACTORY, cache=None):
    if cache is not None and day in cache:
        return cache[day]
    entry = FactoryCalendar.objects.filter(
        factory_text=factory, work_date=day
    ).first()
    # No explicit FactoryCalendar entry means no available machine hours.
    hours = (Decimal(entry.work_hours or 0) + Decimal(entry.ot_hours or 0)) if entry is not None and entry.is_workday else Decimal('0')
    minutes = int(Decimal(hours) * 60)
    if minutes < 0:
        raise ValueError(f'{factory} {day} 工廠工時不可為負數')
    if cache is not None:
        cache[day] = minutes
    return minutes


def _calendar_span(days):
    days = sorted(set(days))
    if not days:
        return []
    result = []
    day = days[0]
    while day <= days[-1] and len(result) < 400:
        result.append(day)
        day += timedelta(days=1)
    return result


def _calendar_display(days, factory=PMP_FACTORY):
    """Calendar metadata for both read-only grids; no default working hours."""
    days = sorted(set(days))
    if not days:
        return {}
    entries = {e.work_date: e for e in FactoryCalendar.objects.filter(
        factory_text=factory, work_date__gte=days[0], work_date__lte=days[-1])}
    result = {}
    for day in days:
        e = entries.get(day)
        work = float(getattr(e, 'work_hours', 0) or 0) if e else 0
        ot = float(getattr(e, 'ot_hours', 0) or 0) if e else 0
        total = (work + ot) if e and e.is_workday else 0
        is_workday = bool(getattr(e, 'is_workday', True)) if e else False
        if total <= 0 or not is_workday:
            status = 'off'
        elif ot > 0:
            status = 'ot'
        else:
            status = 'normal'
        result[day.isoformat()] = {'status': status, 'hours': total, 'work_hours': work, 'ot_hours': ot}
    return result


def _calendar_workday(day, cache=None):
    return _calendar_minutes(day, cache=cache) > 0


def _holidays():
    # Holiday is an existing model, field hdate_date per view_machines.py.
    matches = [m for m in apps.get_models() if m.__name__ == 'Holiday']
    if not matches:
        return set()
    return set(matches[0].objects.values_list('hdate_date', flat=True))



def _safe_default_start(day, days=3):
    """Optional UI default only. Missing calendar must never break plan lists."""
    if not day:
        return None
    remaining = max(0, int(days))
    cursor = day
    # One batched calendar lookup; avoid one DB query per missing date.
    lower = day - timedelta(days=366)
    workdays = set(FactoryCalendar.objects.filter(
        factory_text=PMP_FACTORY, work_date__gte=lower, work_date__lt=day,
        is_workday=True,
    ).filter(
        Q(work_hours__gt=0) | Q(ot_hours__gt=0)
    ).values_list('work_date', flat=True))
    while remaining:
        cursor -= timedelta(days=1)
        if cursor < lower:
            return None
        if cursor in workdays:
            remaining -= 1
    return cursor


def _require_confirmed_daily_plan(source_plan_id):
    Plan = _daily_plan_model()
    plan = Plan.objects.filter(pk=source_plan_id).first()

    if plan is None:
        raise ValueError('來源 DAILY PLAN 不存在')

    if plan.status != Plan.Status.CONFIRMED:
        raise ValueError(
            f'DAILY PLAN #{source_plan_id} 尚未 Confirm，不能建立或匯入 PMP'
        )

    return plan

def _daily_plan_model():
    """Resolve the plan model through DailyPlanAllocation -> item -> plan."""
    allocation = _source_model()
    item_model = allocation._meta.get_field('item').remote_field.model
    return item_model._meta.get_field('plan').remote_field.model


def _daily_plan_name(source_plan_id):
    Plan = _daily_plan_model()
    plan = Plan.objects.filter(pk=source_plan_id).first()
    if plan is None:
        raise ValueError('來源 DAILY PLAN 不存在')
    name = str(getattr(plan, 'name', '') or '').strip()
    if not name:
        raise ValueError(f'DAILY PLAN #{source_plan_id} 沒有計劃名稱，請先設定名稱')
    return name


def _source_rows(source_plan_id):
    Source = _source_model()
    return list(Source.objects.filter(item__plan_id=source_plan_id, qty_int__gt=0).values(
        'id', 'plan_date', 'qty_int', 'item__work_order_no', 'item__ftystyle_text',
        'item__group_text',  'item__actual_group_text','item__mpo_text', 'item__cpo_text',
        'item__col_text', 'item__size_text',
    ).order_by('plan_date', 'id'))


def _signature(rows):
    raw = json.dumps(rows, default=str, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


@login_required
@require_POST
def pmp_create(request):
    """POST JSON: process, source_plan_id, start_date, early_workdays."""
    try:
        data = _json(request)
        process = str(data['process']).strip()
        source_plan_id = int(data['source_plan_id'])
        Plan = _daily_plan_model()
        source_plan = Plan.objects.filter(pk=source_plan_id).first()

        if not source_plan or source_plan.status != 'CONFIRMED':
            raise ValueError('來源 DAILY PLAN 不存在或尚未確認')

        start = parse_date(data.get('start_date') or '')
        early = int(data.get('early_workdays', 3))
        source_rows = _source_rows(source_plan_id)
        if not source_rows:
            raise ValueError('來源 DAILY PLAN 沒有可匯入數量')
        if not start:
            start = _safe_default_start(min(r['plan_date'] for r in source_rows), early)
            if start is None:
                raise ValueError('工廠日曆不足，請手動輸入最早上線期；既有 PLAN 不受影響')
        from decimal import Decimal, InvalidOperation
        changeover_hours = Decimal(str(data.get('mold_change_hours', 4)))
        if not (Decimal('0') <= changeover_hours <= Decimal('99.99')):
            raise ValueError('換模工時不正確')
        if not process or not start or not (0 <= early <= 365):
            raise ValueError('計劃參數不正確')
        name = f'PMP-{process}-{_daily_plan_name(source_plan_id)}'
        if len(name) > PMPPlan._meta.get_field('name').max_length:
            raise ValueError('自動產生的計劃名稱超過欄位長度')
        with transaction.atomic():
            _require_confirmed_daily_plan(source_plan_id)
            if PMPPlan.objects.filter(source_plan_id=source_plan_id,
                    process=process, ).exists():
                raise ValueError(f'{name} 已存在，同一 DAILY PLAN 的相同制程不可重複建立')
            plan = PMPPlan.objects.create(name=name, process=process,
                source_plan_id=source_plan_id, start_date=start, early_workdays=early,
                mold_change_hours=changeover_hours)
        return JsonResponse({'ok': True, 'plan_id': plan.pk, 'name': plan.name})
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        return _error(exc)


@login_required
@require_POST
def pmp_import(request, plan_id):
    """Rebuild demand and tasks in DRAFT only; refuses to overwrite edited allocations."""
    try:
        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)

            if plan.status != PMPPlan.Status.DRAFT:
                raise ValueError('只能匯入 DRAFT 計劃')

            _require_confirmed_daily_plan(plan.source_plan_id)
            if PMPDailyAllocation.objects.filter(task__demand__plan=plan, is_manual=True).exists():
                raise ValueError('已有人工修改的每日計劃，請先處理後再重新匯入')
            rows = _source_rows(plan.source_plan_id)
            if not rows:
                raise ValueError('來源沒有需求資料')
            if PMPMachineSchedule.objects.filter(task__demand__plan=plan).exists():
                raise ValueError('已有設備排程，請先解除後再重新匯入')
            PMPDemand.objects.filter(plan=plan).delete()
            demands = {}
            details = {}
            source_dues = []
            for row in rows:
                wd = (row['item__work_order_no'] or '').strip()
                if not wd:
                    raise ValueError(f"來源 allocation {row['id']} 缺少 WD")
                if wd not in demands:
                    demands[wd] = PMPDemand.objects.create(plan=plan, work_order_no=wd,
                                                           style_text=row['item__ftystyle_text'] or '',
                                                           group_text=row['item__actual_group_text'] or '',
                                                           pcgroup_text=row['item__group_text'] or '', )
                demand = demands[wd]
                key = (wd, row['item__mpo_text'] or '', row['item__cpo_text'] or '',
                    row['item__col_text'] or '', row['item__size_text'] or '')
                if key not in details:
                    details[key] = PMPDemandDetail.objects.create(demand=demand,
                        mpo_text=key[1], cpo_text=key[2], col_text=key[3], size_text=key[4])
                detail = details[key]
                qty = int(row['qty_int'])
                demand.qty_int += qty
                detail.qty_int += qty
                due = row['plan_date']  # deadline is the DAILY PLAN demand date
                due_obj = PMPDemandDue.objects.create(detail=detail, source_allocation_id=row['id'],
                    source_date=row['plan_date'], due_date=due,
                    earliest_start_date=plan.start_date, qty_int=qty)
                source_dues.append((row, due_obj))
            PMPDemand.objects.bulk_update(demands.values(), ['qty_int'])
            PMPDemandDetail.objects.bulk_update(details.values(), ['qty_int'])

            # A style may have multiple parts, and each SIZE its own mould.
            # Match existing mc_parts by style_text and process; never silently choose an ambiguous model.
            problems = []
            created = 0
            styles = {demand.style_text for demand in demands.values()}
            sizes = {row['item__size_text'] or '' for row, _ in source_dues}
            parts_by_style = {}
            all_parts = list(mc_parts.objects.filter(
                type_text=plan.process, style_text__in=styles, used_bool=True
            ).order_by('part', 'id'))
            for part in all_parts:
                parts_by_style.setdefault(part.style_text, []).append(part)

            details_by_part_size = {}
            all_details = mc_parts_detail.objects.filter(
                part_id__in=[part.pk for part in all_parts],
                size_text__in=sizes,
            ).select_related('model_text')
            for candidate in all_details:
                details_by_part_size.setdefault((candidate.part_id, candidate.size_text), []).append(candidate)

            for sequence, (row, due_obj) in enumerate(source_dues, 1):
                wd = (row['item__work_order_no'] or '').strip()
                demand = demands[wd]
                size = row['item__size_text'] or ''
                parts = parts_by_style.get(demand.style_text, [])
                if not parts:
                    # 查詢此 STYLE 在所有 PROCESS 中是否有 PART
                    existing_parts = list(
                        mc_parts.objects.filter(style_text=demand.style_text).values('type_text',
                                                                                     'part',
                                                                                     'used_bool'))

                    if existing_parts:
                        part_info = '；'.join(f"{p['type_text']} / PART {p['part']} / "
                                             f"{'啟用' if p['used_bool'] else '停用'}" for p in
                                             existing_parts)
                    else:
                        part_info = '資料庫完全找不到此 STYLE 的 PART'
                    problems.append(f'{wd} | '
                                    f'STYLE={demand.style_text or "(空白)"} | '
                                    f'SIZE={size or "(空白)"} | '
                                    f'PROCESS={plan.process} | '
                                    f'找不到啟用的 PART | '
                                    f'{part_info}')
                    continue
                for part in parts:
                    candidates = details_by_part_size.get((part.pk, size), [])
                    if len(candidates) != 1 or not candidates[0].model_text_id:
                        problems.append(f'{wd} PART {part.part} SIZE {size}: MODEL 缺失或不唯一')
                        continue
                    PMPProcessTask.objects.create(
                        demand=demand, source_due=due_obj, source_sequence=sequence,
                        priority=sequence, part_no=part.part, size_text=size,
                        model_text=candidates[0].model_text.name_text,
                        pcs_per_garment=part.pcs_int, takt_seconds=part.ie_int,
                        qty_int=int(row['qty_int']) * part.pcs_int)
                    created += 1
            # 任何需求無法對應到啟用的 PART 或唯一的 MODEL，都不可只匯入一部分：整個匯入回滾。
            if problems:
                unique_problems = list(dict.fromkeys(problems))
                more = f'\n…另有 {len(unique_problems) - 10} 項' if len(unique_problems) > 10 else ''
                raise ValueError(f'來源需求無法對應 PART / MODEL，匯入已取消（共 {len(unique_problems)} 項）：\n'
                                 + '\n'.join(unique_problems[:10]) + more)
            # 每個 MODEL 至少要有一台使用中(is_active=True)的設備可加工；否則整個匯入回滾（不新增）。
            needed_models = set(PMPProcessTask.objects.filter(demand__plan=plan)
                                .values_list('model_text', flat=True))
            active_models = set()
            active_count = 0
            for mc in mc_list.objects.filter(type_text=plan.process, is_active=True).prefetch_related('model_text'):
                active_count += 1
                active_models.update(x.name_text for x in mc.model_text.all())
            if needed_models:
                if not active_count:
                    raise ValueError(f'PROCESS {plan.process} 沒有使用中的設備，無法建立 PLAN')
                missing_models = sorted(needed_models - active_models)
                if missing_models:
                    raise ValueError('找不到使用中的設備可加工以下 MODEL，匯入已取消：' + '、'.join(missing_models))
            plan.source_signature = _signature(rows)
            plan.save(update_fields=['source_signature', 'updated_at'])
        return JsonResponse({'ok': True, 'wd_count': len(demands),
            'task_count': created, 'matching_issues': problems})
    except (PMPPlan.DoesNotExist, ValueError, TypeError) as exc:
        return _error(exc)


@login_required
@require_GET
def pmp_demand_data(request, plan_id):
    try:
        plan = PMPPlan.objects.get(pk=plan_id)
        rows = list(PMPProcessTask.objects.filter(demand__plan=plan).values(
            'id', 'demand__work_order_no', 'demand__style_text', 'part_no',
            'size_text', 'model_text', 'pcs_per_garment', 'takt_seconds', 'qty_int'))
        source_changed = plan.source_signature != _signature(_source_rows(plan.source_plan_id))
        return JsonResponse({'ok': True, 'plan_id': plan.id,
            'source_changed': source_changed, 'tasks': rows})
    except (PMPPlan.DoesNotExist, ValueError) as exc:
        return _error(exc)


@login_required
@require_POST
def pmp_set_daily_qty(request, plan_id):
    """POST JSON: task_id, prod_date, qty_int. Updates a manually locked daily quantity."""
    try:
        data = _json(request)
        task_id = int(data['task_id'])
        prod_date = parse_date(data['prod_date'])
        qty = int(data['qty_int'])
        if not prod_date or qty < 0:
            raise ValueError('日期或數量不正確')
        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != PMPPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 可修改')
            if prod_date < plan.start_date or not _calendar_workday(prod_date):
                raise ValueError('不可排在開始日前或非工作日')
            task = PMPProcessTask.objects.select_for_update().get(pk=task_id, demand__plan=plan)
            current = PMPDailyAllocation.objects.filter(task=task).exclude(prod_date=prod_date).aggregate(n=Sum('qty_int'))['n'] or 0
            if current + qty > task.qty_int:
                raise ValueError('每日分配合計不可超過任務加工數量')
            # Protect already confirmed machine schedules from silent changes.
            if task.machine_schedules.filter(status='CONFIRMED').exists():
                raise ValueError('已有確認的設備排程，請先解除確認')
            PMPDailyAllocation.objects.update_or_create(task=task, prod_date=prod_date,
                defaults={'qty_int': qty, 'is_manual': True})
        return JsonResponse({'ok': True, 'allocated_qty': current + qty,
            'remaining_qty': task.qty_int - current - qty})
    except (KeyError, TypeError, ValueError, PMPPlan.DoesNotExist,
            PMPProcessTask.DoesNotExist) as exc:
        return _error(exc)


@login_required
@require_GET
def pmp_home(request):
    return render(request, 'pmp/pmp_home.html')


@login_required
@require_GET
def pmp_sources(request):
    """List confirmed Daily Plans available for the selected process."""
    try:
        process = (request.GET.get('process') or '').strip()
        if not process:
            return JsonResponse({'ok': True, 'sources': []})

        Source = _source_model()
        Plan = _daily_plan_model()

        # 排除已建立相同 DAILY PLAN + PROCESS 的組合
        used_plan_ids = PMPPlan.objects.filter(
            process=process
        ).values_list('source_plan_id', flat=True)

        ids = list(
            Source.objects.filter(
                qty_int__gt=0,
                item__plan__status='CONFIRMED',
            )
            .exclude(item__plan_id__in=used_plan_ids)
            .values_list('item__plan_id', flat=True)
            .distinct()
            .order_by('-item__plan_id')[:150]
        )

        names = dict(
            Plan.objects.filter(pk__in=ids).values_list('pk', 'name')
        )

        from django.db.models import Min
        # 每個 DAILY PLAN 可能包含多個款號；下拉選單只顯示其中一個代表款號。
        styles = {
            r['item__plan_id']: (r['style'] or '')
            for r in Source.objects.filter(
                item__plan_id__in=ids,
                qty_int__gt=0,
            ).values('item__plan_id').annotate(
                style=Min('item__ftystyle_text')
            )
        }
        first_dates = {
            r['item__plan_id']: r['first_date']
            for r in Source.objects.filter(
                item__plan_id__in=ids,
                qty_int__gt=0,
            ).values('item__plan_id').annotate(
                first_date=Min('plan_date')
            )
        }

        defaults = {
            pk: _safe_default_start(first_dates.get(pk), 3)
            for pk in ids
        }

        return JsonResponse({
            'ok': True,
            'sources': [
                {
                    'id': pk,
                    'label': str(names.get(pk) or f'未命名 #{pk}'),
                    'style': str(styles.get(pk) or '').strip(),
                    'first_demand_date': (
                        first_dates[pk].isoformat()
                        if first_dates.get(pk) else None
                    ),
                    'default_start_date': (
                        defaults[pk].isoformat()
                        if defaults.get(pk) else None
                    ),
                }
                for pk in ids
            ],
        })
    except (ValueError, TypeError) as exc:
        return _error(exc)


@login_required
@require_GET
def pmp_plans(request):
    plans = list(PMPPlan.objects.order_by('-id').values('id', 'name', 'process', 'source_plan_id',
        'start_date', 'early_workdays', 'mold_change_hours', 'source_order_date_required',
        'status')[:200])
    return JsonResponse({'ok': True, 'plans': plans})

@login_required
@require_POST
def pmp_update_settings(request, plan_id):
    from decimal import Decimal, InvalidOperation

    try:
        data = _json(request)
        new_start = parse_date(str(data.get('start_date') or ''))
        early = int(data.get('early_workdays'))
        changeover = Decimal(str(data.get('mold_change_hours')))
        source_order_required = data.get('source_order_date_required')

        if not isinstance(source_order_required, bool):
            raise ValueError('來源順序日期設定格式錯誤')
        if not new_start:
            raise ValueError('Earliest Start Date 格式錯誤')
        if not 0 <= early <= 365:
            raise ValueError('Early Workdays 必須介乎 0 至 365')
        if not Decimal('0') <= changeover <= Decimal('99.99'):
            raise ValueError('Changeover Hours 必須介乎 0 至 99.99')

        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)

            # if plan.status != PMPPlan.Status.DRAFT:
            #     raise ValueError('只有 DRAFT PLAN 可以修改設定')

            old_start = plan.start_date

            plan.start_date = new_start
            plan.early_workdays = early
            plan.mold_change_hours = changeover
            plan.source_order_date_required = source_order_required
            plan.save(update_fields=[
                'start_date',
                'early_workdays',
                'mold_change_hours', 'source_order_date_required',
                'updated_at',
            ])

            if old_start != new_start:
                PMPDemandDue.objects.filter(
                    detail__demand__plan=plan,
                    earliest_start_date=old_start,
                ).update(earliest_start_date=new_start)

        return JsonResponse({
            'ok': True,
            'message': 'PLAN SETTINGS 已儲存',
            'settings': {
                'start_date': new_start.isoformat(),
                'early_workdays': early,
                'mold_change_hours': str(changeover),
                'source_order_date_required': source_order_required,
            },
        })

    except (
        KeyError, TypeError, ValueError, InvalidOperation,
        PMPPlan.DoesNotExist,
    ) as exc:
        return _error(exc)
@login_required
@require_POST
def pmp_confirm_plan(request, plan_id):
    """只確認 PLAN 需求，不計算或寫入機器排程。"""
    try:
        _json(request)

        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)

            if plan.status != PMPPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT PLAN 可以 Confirm')

            tasks = list(
                PMPProcessTask.objects.filter(
                    demand__plan=plan
                ).select_related('source_due').order_by('pk')
            )

            if not tasks:
                raise ValueError('PLAN 沒有加工任務，請先匯入需求')

            allocation_task_ids = set(
                PMPDailyAllocation.objects.filter(
                    task__demand__plan=plan
                ).values_list('task_id', flat=True)
            )

            for task in tasks:
                if not task.source_due_id:
                    raise ValueError(f'TASK #{task.pk} 缺少來源交期')

                if task.qty_int <= 0 or task.takt_seconds <= 0:
                    raise ValueError(f'TASK #{task.pk} 數量或加工秒數不正確')

                if task.source_due.qty_int * task.pcs_per_garment != task.qty_int:
                    raise ValueError(f'TASK #{task.pk} 來源數量不一致')

                # 沒有 DAILY ALLOCATION 時建立 0 PCS 來源紀錄。
                # Global APS 會以 TASK 實際需求量進行排程。
                if task.pk not in allocation_task_ids:
                    PMPDailyAllocation.objects.create(
                        task=task,
                        prod_date=plan.start_date,
                        qty_int=0,
                        is_manual=False,
                    )

            plan.status = PMPPlan.Status.CONFIRMED
            plan.save(update_fields=['status', 'updated_at'])

        return JsonResponse({
            'ok': True,
            'status': 'CONFIRMED',
            'message': 'PLAN 已確認；尚未計算或寫入機器排程。',
        })

    except (
        ValueError, TypeError, PMPPlan.DoesNotExist,
    ) as exc:
        return _error(exc)
@login_required
@require_POST
def pmp_delete_plan(request, plan_id):
    """Delete one PMP plan and its descendants in FK-safe order.

    Never touch DailyPlan, work orders or machine master data.
    """
    try:
        payload = _json(request)
        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != PMPPlan.Status.DRAFT:
                raise ValueError('Confirmed plans must be released before deletion')
            if payload.get('confirm_name') != plan.name:
                raise ValueError('計劃名稱確認不一致，已取消刪除')
            tasks = PMPProcessTask.objects.filter(demand__plan=plan)
            PMPMachineSchedule.objects.filter(task__in=tasks).delete()
            PMPDailyAllocation.objects.filter(task__in=tasks).delete()
            # Must remove tasks before dues due to source_due FK.
            tasks.delete()
            PMPDemandDue.objects.filter(detail__demand__plan=plan).delete()
            PMPDemandDetail.objects.filter(demand__plan=plan).delete()
            PMPDemand.objects.filter(plan=plan).delete()
            plan.delete()
        return JsonResponse({'ok': True, 'deleted_plan_id': plan_id})
    except PMPPlan.DoesNotExist:
        return _error(ValueError('計劃不存在或已刪除'))
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)



@login_required
@require_POST
def pmp_release_plan(request, plan_id):
    """Release all schedules for a confirmed plan after checking global locks."""
    try:
        body = _json(request)
        confirm = body.get('confirm') is True
        confirmed_locked_dates = {
            (
                str(item.get('machine_text', '')),
                str(item.get('prod_date', '')),
            )
            for item in body.get('confirmed_locked_dates', [])
            if isinstance(item, dict)
        }

        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != PMPPlan.Status.CONFIRMED:
                raise ValueError('Only confirmed plans can be released')

            schedules = PMPMachineSchedule.objects.filter(
                task__demand__plan=plan
            )
            machine_dates = set(
                schedules.values_list('machine_text', 'prod_date')
            )

            # 僅保留此 PLAN 實際排程中、仍被全局鎖定的機器/日期。
            locked_pairs = (
                _locked_machine_dates(plan.process, machine_dates)
                & machine_dates
            )
            locked_dates = [
                {
                    'process': plan.process,
                    'machine_text': machine,
                    'prod_date': day.isoformat(),
                }
                for machine, day in sorted(
                    locked_pairs,
                    key=lambda pair: (str(pair[0]), str(pair[1])),
                )
            ]
            current_locked_set = {
                (item['machine_text'], item['prod_date'])
                for item in locked_dates
            }

            # 初次請求：有全局鎖定日期時，只回傳警告，不刪除資料。
            if locked_dates and not confirm:
                return JsonResponse({
                    'ok': True,
                    'needs_confirmation': True,
                    'locked_dates': locked_dates,
                })

            # 確認請求：若鎖定清單已改變，要求使用者重新確認。
            if (
                locked_dates
                and confirm
                and current_locked_set != confirmed_locked_dates
            ):
                return JsonResponse({
                    'ok': True,
                    'needs_confirmation': True,
                    'locked_dates': locked_dates,
                    'updated': True,
                })

            # 使用者已確認，刪除該 PLAN 的所有排程，包括個別鎖定列。
            deleted, _ = schedules.delete()
            plan.status = PMPPlan.Status.DRAFT
            plan.save(update_fields=['status', 'updated_at'])

        return JsonResponse({
            'ok': True,
            'status': 'DRAFT',
            'deleted_schedule_rows': deleted,
        })

    except PMPPlan.DoesNotExist:
        return _error(ValueError('Plan not found'))
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)



@login_required
@require_GET
def pmp_matrix(request, plan_id):
    try:
        plan = PMPPlan.objects.get(pk=plan_id)
        tasks = list(PMPProcessTask.objects.filter(demand__plan=plan)
                     .select_related('demand', 'source_due__detail').order_by('source_sequence', 'part_no', 'id'))
        allocations = PMPDailyAllocation.objects.filter(task__in=tasks).order_by('prod_date')
        allocation_map = defaultdict(list)
        for a in allocations:
            allocation_map[a.task_id].append({
                'date': a.prod_date.isoformat(), 'qty': a.qty_int, 'manual': a.is_manual})
        dues = PMPDemandDue.objects.filter(detail__demand__plan=plan).select_related('detail')
        due_map = defaultdict(list)
        for d in dues:
            due_map[(d.detail.demand_id, d.detail.size_text)].append({
                'source_date': d.source_date.isoformat(),
                'due_date': d.due_date.isoformat(),
                'earliest_start_date': d.earliest_start_date.isoformat() if d.earliest_start_date else None,
                'due_id': d.pk, 'qty': d.qty_int})
        # MPO/COL may be many-to-one with a process TASK (WD + PART + SIZE).
        # Display all distinct source values; do not attribute TASK allocations to a single PO.
        detail_values = defaultdict(lambda: {'mpo': set(), 'col': set()})
        for d in PMPDemandDetail.objects.filter(demand__plan=plan).only(
                'demand_id', 'size_text', 'mpo_text', 'col_text'):
            key = (d.demand_id, d.size_text)
            if d.mpo_text:
                detail_values[key]['mpo'].add(d.mpo_text)
            if d.col_text:
                detail_values[key]['col'].add(d.col_text)
        daily_plan_name = _daily_plan_name(plan.source_plan_id)
        data = []
        source_dates = []
        for t in tasks:
            arr = allocation_map[t.id]
            scheduled = sum(x['qty'] for x in arr)
            demand_date = None
            demand_dates = []

            if t.source_due_id:
                demand_date = t.source_due.source_date.isoformat()
                source_dates.append(t.source_due.source_date)
                demand_dates.append({'date': demand_date, 'qty': t.qty_int, })

            data.append({
                'id': t.id, 'wd': t.demand.work_order_no,
                'style': t.demand.style_text,
                'group': t.demand.group_text,          # ACTUAL GROUP
                'pcgroup': t.demand.pcgroup_text,      # PC GROUP
                'daily_plan_name': daily_plan_name,
                'mpo': t.source_due.detail.mpo_text if t.source_due_id else '',
                'col': t.source_due.detail.col_text if t.source_due_id else '',
                'source_sequence': t.source_sequence,
                'part': t.part_no, 'size': t.size_text, 'model': t.model_text,
                'pcs_per_garment': t.pcs_per_garment, 'takt_seconds': t.takt_seconds,
                'qty': t.qty_int, 'scheduled': scheduled,
                'remaining': t.qty_int - scheduled, 'demand_dates': demand_dates,
                'dues': ([{'source_date': t.source_due.source_date.isoformat(),
                           'due_date': t.source_due.due_date.isoformat(),
                           'earliest_start_date': t.source_due.earliest_start_date.isoformat() if t.source_due.earliest_start_date else None,
                           'due_id': t.source_due_id, 'qty': t.source_due.qty_int}] if t.source_due_id else []),
                'allocations': arr,
            })
        return JsonResponse({'ok': True, 'plan': {
            'id': plan.id, 'name': plan.name, 'process': plan.process,
            'start_date': plan.start_date.isoformat(), 'early_workdays': plan.early_workdays,
            'mold_change_hours': str(plan.mold_change_hours), 'status': plan.status},
            'tasks': data,
            'calendar_details': _calendar_display(_calendar_span(source_dates))})
    except PMPPlan.DoesNotExist:
        return _error(ValueError('PMP 計劃不存在'))


@login_required
@require_POST
def pmp_auto_allocate(request, plan_id):
    """Schedule against actual machine capacity, as late as possible before due dates.

    The operation is atomic. Existing manual allocations are deliberately protected:
    they require a separate locked-machine scheduling workflow before automation.
    """
    try:
        _json(request)
        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != PMPPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 計劃可以 Reallocate')
            tasks = list(PMPProcessTask.objects.filter(demand__plan=plan)
                         .select_for_update().order_by('priority', 'pk'))
            if not tasks:
                raise ValueError('沒有加工任務，請先匯入來源需求')
            ids = [t.pk for t in tasks]
            if PMPMachineSchedule.objects.filter(task_id__in=ids).exists():
                raise ValueError('已有設備排程，不可覆蓋；請先處理原排程')
            if PMPDailyAllocation.objects.filter(task_id__in=ids, is_manual=True).exists():
                raise ValueError('此 PLAN 有人工安排，為避免覆蓋或違反鎖定安排，暫不允許自動 Reallocate')
            # Placeholder allocations exist only inside this transaction. APS
            # uses original due rows, not these placeholder dates, to schedule.
            PMPDailyAllocation.objects.filter(task_id__in=ids, is_manual=False).delete()
            PMPDailyAllocation.objects.bulk_create([
                PMPDailyAllocation(task_id=t.pk, prod_date=plan.start_date,
                                   qty_int=t.qty_int, is_manual=False) for t in tasks
            ])

            preview = build_machine_preview(plan_id)
            if any(g.get('qty', 0) == 0 for g in preview['gaps']):
                raise ValueError('換模或工時檢查未通過，沒有保存任何變更：' +
                                 '; '.join(g['reason'] for g in preview['gaps'] if not g.get('qty')))
            # Replace placeholder dates with the machine APS's actual dates.
            # A shortage is allowed as an explicit unallocated demand, never
            # silently scheduled on a day with no available capacity.
            by_task_date = defaultdict(int)
            for row in preview['rows']:
                by_task_date[(row['task_id'], date.fromisoformat(row['prod_date']))] += row['qty_int']
            PMPDailyAllocation.objects.filter(task_id__in=ids, is_manual=False).delete()
            # PMPDailyAllocation.objects.bulk_create([
            #     PMPDailyAllocation(task_id=task_id, prod_date=day,
            #                        qty_int=qty, is_manual=False)
            #     for (task_id, day), qty in by_task_date.items() if qty > 0
            # ])
            allocation_rows = [
                PMPDailyAllocation(task_id=task_id, prod_date=day, qty_int=qty, is_manual=False) for
                (task_id, day), qty in by_task_date.items() if qty > 0]

            # 完全未排入設備的 TASK，也必須保留一筆 0 PCS 分配紀錄
            allocated_task_ids = {task_id for task_id, _ in by_task_date}

            allocation_rows.extend([
                PMPDailyAllocation(task_id=t.pk, prod_date=plan.start_date, qty_int=0,
                    is_manual=False) for t in tasks if t.pk not in allocated_task_ids])

            PMPDailyAllocation.objects.bulk_create(allocation_rows)

            total = sum(t.qty_int for t in tasks)
            allocated = sum(by_task_date.values())
        return JsonResponse({'ok': True, 'task_count': len(tasks), 'total_qty': total,
                             'allocated_qty': allocated, 'remaining_qty': total-allocated,
                             'unfilled': preview['gaps'],
                             'message': '已按設備產能及交期倒排；設備尚未確認保存'})
    except (KeyError, TypeError, ValueError, PMPPlan.DoesNotExist) as exc:
        return _error(exc)

# Machine APS preview and commit: the preview is recomputed under a DB lock.
# The scheduling implementation is now included directly in views_pmp.py.
from django.core import signing


"""PMP equipment scheduling preview. No DB writes; fail closed on shortages."""
from decimal import Decimal, ROUND_CEILING




def _minutes(qty, seconds):
    return int((Decimal(qty) * Decimal(seconds) / Decimal(60)).to_integral_value(rounding=ROUND_CEILING))


def build_machine_preview(plan_id, holidays=None):
    """Cross-date APS: earliest due first; calendar + machine + mould constraints.

    Daily allocations are a demand baseline, not hard machine-date reservations.
    The original PMPDemandDue deadlines are the hard cutoffs.
    """
    plan = PMPPlan.objects.get(pk=plan_id)
    calendar_cache = {}
    change_minutes = int(Decimal(plan.mold_change_hours) * 60)
    if change_minutes < 0:
        raise ValueError('換模工時不可為負數')

    machines = list(mc_list.objects.filter(type_text=plan.process, is_active=True)
                    .prefetch_related('model_text').order_by('mc_name_text', 'pk'))
    names = [m.mc_name_text for m in machines]
    if not names or any(not n for n in names) or len(set(names)) != len(names):
        raise ValueError('請檢查 mc_list：此 PROCESS 必須有名稱唯一的設備')
    compatible = {m.mc_name_text: {x.name_text for x in m.model_text.all()} for m in machines}
    tasks = {t.pk: t for t in PMPProcessTask.objects.filter(demand__plan=plan)
             .select_related('demand', 'source_due__detail')}
    allocs = list(PMPDailyAllocation.objects.filter(task_id__in=tasks)
                  .order_by('task_id', 'prod_date', 'pk'))
    if not allocs:
        raise ValueError('沒有每日需求分配，請先執行自動分配')
    existing_schedules = list(
        PMPMachineSchedule.objects.filter(task__demand__plan=plan).select_related(
            'task__demand').order_by('machine_text', 'prod_date', 'sequence', 'pk'))

    confirmed_schedules = [row for row in existing_schedules if
        row.status == PMPMachineSchedule.Status.CONFIRMED]

    draft_schedules = [row for row in existing_schedules if
        row.status == PMPMachineSchedule.Status.DRAFT]

    if confirmed_schedules:
        raise ValueError('此計劃已有正式確認的設備排程，不可重新預覽')

    if draft_schedules:
        rows = []
        for r in draft_schedules:
            task = r.task
            rows.append(
                {'schedule_id': r.pk, 'allocation_id': r.allocation_id, 'task_id': r.task_id,
                    'wd': task.demand.work_order_no, 'part': task.part_no, 'size': task.size_text,
                    'model_text': r.model_text, 'plan_text': (f'{task.demand.work_order_no} / PART '
                                                              f'{task.part_no} / {task.size_text}'),
                    'machine_text': r.machine_text, 'prod_date': r.prod_date.isoformat(),
                    'qty_int': r.qty_int, 'production_minutes': r.production_minutes,
                    'changeover_minutes': r.changeover_minutes, 'sequence': r.sequence, })

        task_qty = {t.pk: t.qty_int for t in PMPProcessTask.objects.filter(demand__plan=plan)}

        scheduled_qty_by_task = defaultdict(int)
        for row in rows:
            scheduled_qty_by_task[row['task_id']] += row['qty_int']

        gaps = [
            {'task_id': task_id, 'date': None, 'qty': qty - scheduled_qty_by_task.get(task_id, 0),
                'reason': '尚未安排設備', } for task_id, qty in task_qty.items() if
            scheduled_qty_by_task.get(task_id, 0) < qty]

        due_shortages = []
        for task in PMPProcessTask.objects.filter(demand__plan=plan).select_related('source_due'):
            if not task.source_due_id:
                continue

            completed = sum(row['qty_int'] for row in rows if
                            row['task_id'] == task.pk and date.fromisoformat(
                                row['prod_date']) <= task.source_due.due_date)

            if completed < task.qty_int:
                due_shortages.append({'task_id': task.pk, 'due_date': str(task.source_due.due_date),
                    'qty': task.qty_int - completed, })

        scheduled_days = {date.fromisoformat(row['prod_date']) for row in rows}

        return {'plan_id': plan.pk, 'rows': rows, 'gaps': gaps, 'due_shortages': due_shortages,
            'scheduled_qty': sum(row['qty_int'] for row in rows),
            'demand_qty': sum(task_qty.values()),
            'calendar': {str(day): _calendar_minutes(day) for day in sorted(scheduled_days)},
            'calendar_details': _calendar_display(_calendar_span(sorted(scheduled_days))), }

    allocation_by_task = defaultdict(list)
    for a in allocs:
        allocation_by_task[a.task_id].append(a)

    for t in tasks.values():
        if sum(a.qty_int for a in allocation_by_task[t.pk]) > t.qty_int:
            raise ValueError(f'TASK #{t.pk} 每日需求超出加工總量')

    # Each source allocation is a distinct demand, including MPO/COL/SIZE.
    # Tasks from the same source allocation (different PART) form one stage.
    jobs = []
    for t in tasks.values():
        if t.source_due_id and t.source_due.due_date != t.source_due.source_date:
            raise ValueError("舊交期仍使用提前完成規則，請重新匯入需求")
        if not t.source_due_id:
            raise ValueError('舊 TASK 尚未保存來源順序，請重新匯入 DAILY PLAN')
        if t.source_due.qty_int * t.pcs_per_garment != t.qty_int:
            raise ValueError(f'TASK #{t.pk} 來源數量不一致')
        jobs.append((t.source_sequence, t.part_no, t.pk,
                     t.source_due.due_date, t.qty_int))
    jobs.sort()

    # 全局鎖定日期不可安排新排程
    latest_due = max(job[3] for job in jobs)
    locked_pairs = set(
        PMPMachineDateLock.objects.filter(
            process=plan.process,
            is_locked=True,
            machine_text__in=names,
            prod_date__gte=plan.start_date,
            prod_date__lte=latest_due,
        ).values_list('machine_text', 'prod_date')
    )

    occupied = defaultdict(int)
    sequence_count = defaultdict(int)
    # Each day's previous model follows actual sequence. Across dates, retain the
    # most recent earlier known model (including confirmed schedules).
    models_by_day = {}
    existing = PMPMachineSchedule.objects.filter(
        status=PMPMachineSchedule.Status.CONFIRMED, machine_text__in=names
    ).order_by('machine_text', 'prod_date', 'sequence', 'pk')
    for r in existing:
        key = (r.machine_text, r.prod_date)
        occupied[key] += r.production_minutes + r.changeover_minutes
        sequence_count[key] = max(sequence_count[key], r.sequence)
        models_by_day[key] = r.model_text
    for (machine, day), used in occupied.items():
        limit = _calendar_minutes(day, cache=calendar_cache)
        if used > limit:
            raise ValueError(f'{machine} {day} 既有排程超過 FactoryCalendar 工時')

    planned, gaps = [], []
    assigned_by_task_date = defaultdict(int)

    def previous_model(machine, day):
        earlier = [d for (m, d) in models_by_day if m == machine and d <= day]
        return models_by_day[(machine, max(earlier))] if earlier else None

    # Strict sequence with intra-day minute offsets. A later source allocation
    # may start on the SAME date, but never before the preceding stage finishes.
    # All times are working minutes from the beginning of the factory day.
    from itertools import groupby
    cursor_day = plan.start_date
    cursor_minute = 0
    for source_sequence, group_iter in groupby(jobs, key=lambda j: j[0]):
        stage = list(group_iter)
        stage_due = min(j[3] for j in stage)
        stage_earliest = plan.start_date
        if cursor_day > stage_due:
            for _, _, task_id, _, required in stage:
                gaps.append({'task_id': task_id, 'date': str(stage_due),
                             'qty': required, 'reason': '嚴格順序下已超過最遲完成日'})
            continue

        candidates = []
        d = max(cursor_day, stage_earliest, plan.start_date)
        while d <= stage_due:
            if _calendar_minutes(d, cache=calendar_cache) > 0:
                candidates.append(d)
            d += timedelta(days=1)
        chosen = None
        # 倒排
        # for candidate in reversed(candidates):
        # 正排
        for candidate in candidates:
            trial_occupied = occupied.copy()
            trial_models = models_by_day.copy()
            trial_sequences = sequence_count.copy()
            trial_rows = []
            success = True
            # Earliest possible start for this candidate; do not move behind
            # the end of the preceding DAILY PLAN allocation.
            task_cursor_day = candidate
            task_cursor_minute = cursor_minute if candidate == cursor_day else 0
            for _, _, task_id, due_date, required in stage:
                task = tasks[task_id]
                eligible = [m for m in names if task.model_text in compatible[m]]
                left = required
                day = task_cursor_day
                earliest_minute = task_cursor_minute
                last_finish = None
                while day <= due_date and left:
                    limit = _calendar_minutes(day, cache=calendar_cache)
                    if limit > 0 and earliest_minute < limit:
                        for machine in sorted(eligible, key=lambda m: (
                                max(trial_occupied[(m, day)], earliest_minute), m)):
                            if not left:
                                break
                            key = (machine, day)
                            if key in locked_pairs:
                                continue
                            # The machine cannot start before the preceding
                            # source stage has finished (possibly on another machine).
                            start_minute = max(trial_occupied[key], earliest_minute)
                            earlier = [x for x in trial_models if x[0] == machine and x[1] <= day]
                            previous = trial_models[max(earlier, key=lambda x: x[1])] if earlier else None
                            change = change_minutes if previous and previous != task.model_text else 0
                            free = limit - start_minute - change
                            qty = min(left, max(0, free) * 60 // task.takt_seconds)
                            if qty <= 0:
                                continue
                            prod = _minutes(qty, task.takt_seconds)
                            if prod > free:
                                continue
                            finish_minute = start_minute + change + prod
                            trial_sequences[key] += 1
                            # allocation_by_task = defaultdict(list)
                            trial_rows.append({
                                'allocation_id': allocation_by_task[task_id][0].pk,
                                'task_id': task.pk, 'wd': task.demand.work_order_no,
                                'part': task.part_no, 'size': task.size_text,
                                'model_text': task.model_text, 'machine_text': machine,
                                'prod_date': str(day), 'sequence': trial_sequences[key],
                                'qty_int': qty, 'production_minutes': prod,
                                'changeover_minutes': change,
                                'start_minute': start_minute, 'end_minute': finish_minute,
                                'plan_text': f'{task.demand.work_order_no} / PART {task.part_no} / {task.size_text}',
                            })
                            # Include idle time before the start, so subsequent
                            # tasks cannot be inserted ahead of this stage.
                            trial_occupied[key] = finish_minute
                            trial_models[key] = task.model_text
                            last_finish = max(last_finish or (day, 0), (day, finish_minute))
                            left -= qty
                    if left:
                        day += timedelta(days=1)
                        earliest_minute = 0
                if left or last_finish is None:
                    success = False
                    break
                # Within a source allocation, PART tasks are conservatively
                # serial too. This guarantees strict order without overlap.
                task_cursor_day, task_cursor_minute = last_finish
            if success:
                chosen = (trial_rows, trial_occupied, trial_models,
                          trial_sequences, task_cursor_day, task_cursor_minute)
                break
        # if chosen is None:
        #     for _, _, task_id, due_date, required in stage:
        #         gaps.append({'task_id': task_id, 'date': str(due_date),
        #                      'qty': required, 'reason': '嚴格順序 / 設備產能 / 交期無法同時滿足'})
        #     continue
        if chosen is None:
            for _, _, task_id, due_date, required in stage:
                task = tasks[task_id]
                eligible = [m for m in names if task.model_text in compatible[m]]

                if not eligible:
                    reason = f'無適用設備：MODEL {task.model_text} 沒有設備支援'

                elif cursor_day > due_date:
                    reason = f'嚴格生產順序：前序 TASK 尚未完成，已超過交期 {due_date}'

                else:
                    working_days = [d for d in
                        range((due_date - max(cursor_day, plan.start_date)).days + 1) if
                        _calendar_minutes(max(cursor_day, plan.start_date) + timedelta(days=d),
                            cache=calendar_cache) > 0]

                    if not working_days:
                        reason = f'沒有可用工作日：交期 {due_date} 前沒有 FactoryCalendar 工作日'

                    else:
                        available_days = [max(cursor_day, plan.start_date) + timedelta(days=d) for d
                            in working_days if any((m, max(cursor_day, plan.start_date) + timedelta(
                                days=d)) not in locked_pairs for m in eligible)]

                        if not available_days:
                            reason = '設備日期全部被鎖定：適用設備在可排日期內均不可用'
                        else:
                            reason = '設備產能不足：交期前可用工時不足，可能受設備佔用及換模時間影響'

                gaps.append({'task_id': task_id, 'date': str(due_date), 'qty': required,
                    'reason': reason, })
            continue
        rows, occupied, models_by_day, sequence_count, cursor_day, cursor_minute = chosen
        planned.extend(rows)
        for row in rows:
            assigned_by_task_date[(row['task_id'], date.fromisoformat(row['prod_date']))] += row['qty_int']
        # Do NOT advance a whole day: the next SIZE / COL may use remaining
        # working minutes of the current day.

    # Re-evaluate changeovers in actual chronological machine order.
    # Jobs were generated by due-date priority, so the insertion order is not
    # necessarily the final date order. Recompute before accepting a preview.
    by_machine = defaultdict(list)
    for r in planned:
        by_machine[r['machine_text']].append(r)
    confirmed_by_machine = defaultdict(list)
    for r in PMPMachineSchedule.objects.filter(
            status=PMPMachineSchedule.Status.CONFIRMED,
            machine_text__in=names).order_by('prod_date', 'sequence', 'pk'):
        confirmed_by_machine[r.machine_text].append(r)
    for machine, machine_rows in by_machine.items():
        # Same-day confirmed rows always precede newly proposed rows.
        events = [(r.prod_date, r.sequence, 0, r.model_text, r.changeover_minutes, None)
                  for r in confirmed_by_machine[machine]]
        events += [(date.fromisoformat(r['prod_date']), r['sequence'], 1,
                    r['model_text'], 0, r) for r in machine_rows]
        events.sort(key=lambda x: (x[0], x[2], x[1]))
        last = None
        for day, seq, is_new, model, existing_change, row in events:
            if is_new:
                row['changeover_minutes'] = change_minutes if last and last != model else 0
            last = model
    used_final = defaultdict(int)
    for r in planned:
        used_final[(r['machine_text'], date.fromisoformat(r['prod_date']))] += (
            r['production_minutes'] + r['changeover_minutes'])
    for r in PMPMachineSchedule.objects.filter(
            status=PMPMachineSchedule.Status.CONFIRMED, machine_text__in=names):
        used_final[(r.machine_text, r.prod_date)] += (
            r.production_minutes + r.changeover_minutes)
    for (machine, day), used in used_final.items():
        limit = _calendar_minutes(day, cache=calendar_cache)
        if used > limit:
            gaps.append({'task_id': None, 'date': str(day), 'qty': 0,
                         'reason': f'{machine} 實際換模後超出工廠工時 {used-limit} 分鐘'})
    due_shortages = []
    for task in tasks.values():
        deadline = task.source_due.due_date
        done = sum(q for (tid, d), q in assigned_by_task_date.items()
                   if tid == task.pk and d <= deadline)
        if done < task.qty_int:
            due_shortages.append({'task_id': task.pk, 'due_date': str(deadline),
                                  'qty': task.qty_int - done})
    return {
        'plan_id': plan.pk, 'rows': planned, 'gaps': gaps,
        'due_shortages': due_shortages,
        'scheduled_qty': sum(x['qty_int'] for x in planned),
        'demand_qty': sum(t.qty_int for t in tasks.values()),
        'calendar': {str(d): _calendar_minutes(d, cache=calendar_cache)
                     for d in sorted({date.fromisoformat(r['prod_date']) for r in planned})},
        'calendar_details': _calendar_display(_calendar_span([date.fromisoformat(r['prod_date']) for r in planned])),
    }


def _machine_task_options(plan_id):
    options = []
    plan = PMPPlan.objects.get(pk=plan_id)

    machines = list(
        mc_list.objects.filter(type_text=plan.process, is_active=True)
        .prefetch_related('model_text')
        .order_by('mc_name_text', 'pk')
    )
    compatible = {
        m.mc_name_text: {x.name_text for x in m.model_text.all()}
        for m in machines
    }

    tasks = list(PMPProcessTask.objects.filter(
        demand__plan_id=plan_id
    ).select_related('demand'))
    task_ids = [task.pk for task in tasks]
    allocation_by_task = {}
    for alloc in PMPDailyAllocation.objects.filter(task_id__in=task_ids).order_by('task_id', 'pk'):
        allocation_by_task.setdefault(alloc.task_id, alloc)

    for task in tasks:
        alloc = allocation_by_task.get(task.pk)
        if alloc:
            options.append({
                'task_id': task.pk,
                'allocation_id': alloc.pk,
                'wd': task.demand.work_order_no,
                'part': task.part_no,
                'size': task.size_text,
                'model_text': task.model_text,
                'qty_int': task.qty_int,
                'compatible_machines': sorted(
                    machine_name
                    for machine_name, models in compatible.items()
                    if task.model_text in models
                ),
            })

    return options


def _enrich_machine_matrix_rows(rows):
    """Attach source GROUP/COL to each machine schedule row without changing APS."""
    task_ids = {r.get('task_id') for r in rows if r.get('task_id') is not None}
    tasks = PMPProcessTask.objects.filter(pk__in=task_ids).select_related(
        'demand', 'source_due__detail')
    lookup = {t.pk: t for t in tasks}
    for row in rows:
        task = lookup.get(row.get('task_id'))
        if task:
            row['group'] = task.demand.group_text or ''
            row['col'] = (task.source_due.detail.col_text
                          if task.source_due_id else '')
    return rows


@login_required
@require_GET
def pmp_machine_preview(request, plan_id):
    try:
        result = build_machine_preview(plan_id, _holidays())
        # Signature ties confirmation to the exact preview result.
        result['preview_token'] = signing.dumps(result, salt='pmp-machine-preview', compress=True)
        result['tasks'] = _machine_task_options(plan_id)
        result['ok'] = True
        _enrich_machine_matrix_rows(result.get('rows', []))
        return JsonResponse(result)
    except (PMPPlan.DoesNotExist, ValueError) as exc:
        return _error(exc)



def _validate_machine_draft(plan, baseline, rows):
    """Validate edited draft against live machines, deadlines and calendar."""
    from collections import Counter
    if not isinstance(rows, list) or len(rows) > 20000:
        raise ValueError('設備排程筆數不正確')
    tasks = {t.pk: t for t in PMPProcessTask.objects.filter(
        demand__plan=plan).select_related('demand', 'source_due__detail')}
    machines = list(mc_list.objects.filter(type_text=plan.process, is_active=True)
                    .prefetch_related('model_text'))
    compatibility = {m.mc_name_text: {x.name_text for x in m.model_text.all()}
                     for m in machines}
    baseline_ids = set(PMPDailyAllocation.objects.filter(
        task_id__in=tasks).values_list('pk', flat=True))
    alloc_tasks = dict(PMPDailyAllocation.objects.filter(
        pk__in=baseline_ids).values_list('pk', 'task_id'))
    # Preserve each TASK's scheduled quantity from the signed baseline.
    # A preview may have shortages; moving rows must not invent or erase PCS.
    # Allow filling previously unscheduled demand; never exceed source TASK quantity.
    expected = Counter({tid: t.qty_int for tid, t in tasks.items()})
    baseline_qty = Counter()
    for baseline_row in baseline['rows']:
        baseline_qty[int(baseline_row['task_id'])] += int(baseline_row['qty_int'])
    produced = Counter()
    by_task_date = defaultdict(int)
    # Other plans' confirmed rows reserve time, and their last moulds
    # determine the first mould transition.
    events = defaultdict(list)
    existing = PMPMachineSchedule.objects.filter(
        status=PMPMachineSchedule.Status.CONFIRMED,
        machine_text__in=compatibility).order_by(
            'machine_text', 'prod_date', 'sequence', 'pk')
    for old in existing:
        events[old.machine_text].append(
            (old.prod_date, 0, old.sequence, old.model_text,
             old.production_minutes, old.changeover_minutes, None))
    _assert_schedule_rows_unlocked(rows, plan.process)
    normalized = []
    for idx, raw in enumerate(rows):
        try:
            task_id = int(raw['task_id'])
            allocation_id = int(raw['allocation_id'])
            machine = str(raw['machine_text'])
            day = parse_date(str(raw['prod_date']))
            qty = int(raw['qty_int'])
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f'第 {idx+1} 筆資料不正確') from exc
        task = tasks.get(task_id)
        if not task or alloc_tasks.get(allocation_id) != task_id:
            raise ValueError('任務或原始需求分配不屬於此計劃')
        if qty <= 0 or qty > task.qty_int:
            raise ValueError(f'TASK #{task_id} 加工數量不正確')
        if not day or day < plan.start_date or _calendar_minutes(day) <= 0:
            raise ValueError(f'{machine} {day} 非有效工作日')
        if machine not in compatibility or task.model_text not in compatibility[machine]:
            raise ValueError(f'{machine} 不支援 MODEL {task.model_text}')
        if not task.source_due_id:
            raise ValueError(f'TASK #{task_id} 找不到對應來源需求，請重新匯入')
        if day > task.source_due.due_date:
            raise ValueError(f'TASK #{task_id} 已超過最遲完成日期')
        produced[task_id] += qty
        by_task_date[(task_id, day)] += qty
        row = {
            'allocation_id': allocation_id, 'task_id': task_id,
            'wd': task.demand.work_order_no, 'part': task.part_no,
            'size': task.size_text, 'model_text': task.model_text,
            'plan_text': f'{task.demand.work_order_no} / PART {task.part_no} / {task.size_text}',
            'machine_text': machine, 'prod_date': day.isoformat(),
            'qty_int': qty, 'production_minutes': _minutes(qty, task.takt_seconds),
            'changeover_minutes': 0, 'sequence': 0,
            'schedule_id': int(raw['schedule_id']) if raw.get('schedule_id') else None,
        }
        normalized.append(row)
        # Draft order is stable in submitted array within each date.
        events[machine].append((day, 1, idx, task.model_text,
                                row['production_minutes'], 0, row))
    for tid in tasks:
        if produced[tid] < baseline_qty[tid]:
            raise ValueError(f'TASK #{tid} 已排數量不可減少：原排 {baseline_qty[tid]} / 修改後 {produced[tid]}')
        if produced[tid] > expected[tid]:
            raise ValueError(f'TASK #{tid} 超過總需求：需求 {expected[tid]} / 修改後 {produced[tid]}')
    # Each TASK belongs to exactly one source due (MPO/COL/SIZE/date).
    # Never reuse another task's demand or multiply the due by the number of tasks.
    due_shortages = []
    for task in tasks.values():
        if not task.source_due_id:
            continue
        deadline = task.source_due.due_date
        needed = task.qty_int
        completed = sum(q for (tid, day), q in by_task_date.items()
                        if tid == task.pk and day <= deadline)
        if completed < needed:
            due_shortages.append({
                'task_id': task.pk, 'due_date': str(deadline),
                'qty': needed - completed,
            })
    change_minutes = int(Decimal(plan.mold_change_hours) * 60)
    if change_minutes < 0:
        raise ValueError('換模時間不可為負')
    occupied = defaultdict(int)
    for machine, group in events.items():
        group.sort(key=lambda e: (e[0], e[1], e[2]))
        last_model = None
        for day, kind, order, model, production, old_change, row in group:
            change = old_change if row is None else (
                change_minutes if last_model and last_model != model else 0)
            occupied[(machine, day)] += production + change
            if row is not None:
                row['changeover_minutes'] = change
                # Existing rows' sequences take precedence on same date.
                row['sequence'] = 1 + sum(
                    1 for e in group if e[0] == day and (
                        e[1] == 0 or (e[1] == 1 and e[2] < order)))
            last_model = model
    for (machine, day), used in occupied.items():
        limit = _calendar_minutes(day)
        if used > limit:
            raise ValueError(f'{machine} {day} 工時超額：{used/60:.2f}H / {limit/60:.2f}H')
    return {
        'plan_id': plan.pk, 'rows': normalized,
        'gaps': [
            {'task_id': tid, 'date': None, 'qty': expected[tid]-produced[tid],
             'reason': '尚未安排設備'}
            for tid in sorted(tasks) if expected[tid] > produced[tid]
        ], 'due_shortages': due_shortages,
        'scheduled_qty': sum(r['qty_int'] for r in normalized),
        'demand_qty': sum(t.qty_int for t in tasks.values()),
        'calendar': {day.isoformat(): _calendar_minutes(day)
                     for _, day in occupied},
        'calendar_details': _calendar_display(_calendar_span([day for _, day in occupied])),
    }


@login_required
@require_POST
def pmp_machine_optimize(request, plan_id):
    """Suggest validated, non-destructive moves. Never persist until confirmation."""
    try:
        payload = _json(request)
        baseline = signing.loads(payload['base_token'],
            salt='pmp-machine-preview', max_age=1800)
        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != PMPPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 計劃可以優化')
            current = build_machine_preview(plan_id)
            if current != baseline:
                raise ValueError('來源資料已變動，請重新預覽')
            rows = payload.get('rows', current['rows'])
            best = _validate_machine_draft(plan, current, rows)
            compatible = defaultdict(list)
            for machine in mc_list.objects.filter(type_text=plan.process, is_active=True).prefetch_related('model_text'):
                for model in machine.model_text.all():
                    compatible[model.name_text].append(machine.mc_name_text)
            # Weighted priorities: due date first, then mould changes and peak load.
            def score(result):
                shortage = sum(int(x['qty']) for x in result['due_shortages'])
                changes = sum(int(x['changeover_minutes']) for x in result['rows'])
                usage = defaultdict(int)
                for r in result['rows']:
                    usage[(r['machine_text'], r['prod_date'])] += (
                        r['production_minutes'] + r['changeover_minutes'])
                load_penalty = sum(
                    (minutes / max(1, result['calendar'].get(day, 480))) ** 2
                    for (_, day), minutes in usage.items())
                return (shortage, changes, round(load_penalty, 5))
            initial_score = score(best)
            # Generate dates from original plan start through the latest scheduled date.
            dates = []
            if best['rows']:
                last_day = max(parse_date(r['prod_date']) for r in best['rows'])
                d = plan.start_date
                while d <= last_day and len(dates) < 120:
                    if _calendar_minutes(d) > 0:
                        dates.append(d.isoformat())
                    d += timedelta(days=1)
            attempts = 0
            accepted = 0
            # A bounded first-improvement search; preserve row totals.
            for _ in range(3):
                improved = False
                for idx, original in enumerate(list(best['rows'])):
                    if attempts >= 350:
                        break
                    targets = [(original['machine_text'], day) for day in dates]
                    targets += [(machine, original['prod_date'])
                                for machine in compatible.get(original['model_text'], [])]
                    targets = sorted(set(targets), key=lambda x: (x[1], x[0]))
                    for machine, day in targets:
                        if attempts >= 350:
                            break
                        if (machine, day) == (original['machine_text'], original['prod_date']):
                            continue
                        # Avoid moves to later dates: due risk should not increase.
                        if day > original['prod_date']:
                            continue
                        attempts += 1
                        candidate = [dict(r) for r in best['rows']]
                        candidate[idx]['machine_text'] = machine
                        candidate[idx]['prod_date'] = day
                        try:
                            trial = _validate_machine_draft(plan, current, candidate)
                        except ValueError:
                            continue
                        if score(trial) < score(best):
                            best = trial
                            accepted += 1
                            improved = True
                            break
                    if improved:
                        break
                if not improved or attempts >= 350:
                    break
            best['preview_token'] = signing.dumps(
                {'base': current, 'edited': best},
                salt='pmp-machine-edit', compress=True)
            best['tasks'] = _machine_task_options(plan_id)
            best['optimization'] = {
                'attempts': attempts, 'accepted_moves': accepted,
                'before': {'shortage_pcs': initial_score[0],
                           'changeover_minutes': initial_score[1]},
                'after': {'shortage_pcs': score(best)[0],
                          'changeover_minutes': score(best)[1]},
            }
            best['ok'] = True
            return JsonResponse(best)
    except (KeyError, ValueError, TypeError, PMPPlan.DoesNotExist,
            signing.BadSignature, signing.SignatureExpired) as exc:
        return _error(exc)


@login_required
@require_POST
def pmp_machine_edit_preview(request, plan_id):
    """Validate a client-edited, unsigned row list against a signed live baseline."""
    try:
        payload = _json(request)
        baseline = signing.loads(payload['base_token'],
            salt='pmp-machine-preview', max_age=1800)
        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != PMPPlan.Status.DRAFT:
                raise ValueError('只有 DRAFT 計劃可以編輯設備排程')
            current = build_machine_preview(plan_id)
            if current != baseline:
                raise ValueError('來源需求、設備或工廠日曆已變動，請重新自動預覽')
            result = _validate_machine_draft(plan, current, payload['rows'])
            # Bind edited rows to current baseline; confirm revalidates both.
            result['preview_token'] = signing.dumps(
                {'base': baseline, 'edited': result},
                salt='pmp-machine-edit', compress=True)
            result['ok'] = True
            result['tasks'] = _machine_task_options(plan_id)
            _enrich_machine_matrix_rows(result.get('rows', []))
            return JsonResponse(result)
    except (KeyError, ValueError, TypeError, PMPPlan.DoesNotExist,
            signing.BadSignature, signing.SignatureExpired) as exc:
        return _error(exc)

@login_required
@require_POST
def pmp_machine_confirm(request, plan_id):
    try:
        payload = _json(request)
        token = payload['preview_token']
        try:
            signed_edit = signing.loads(token, salt='pmp-machine-edit', max_age=1800)
        except signing.BadSignature:
            signed_edit = None
        previous = (signed_edit['base'] if signed_edit is not None else
                    signing.loads(token, salt='pmp-machine-preview', max_age=1800))
        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != PMPPlan.Status.DRAFT:
                raise ValueError('只能確認 DRAFT 計劃')
            result = build_machine_preview(plan_id, _holidays())
            if result != previous:
                raise ValueError('需求或設備排程已變動，請重新預覽')
            if signed_edit is not None:
                result = _validate_machine_draft(plan, result, signed_edit['edited']['rows'])
                if result != signed_edit['edited']:
                    raise ValueError('設備排程驗證結果已變動，請重新預覽')
            if result['gaps'] or result['due_shortages']:
                raise ValueError('存在設備產能缺口或逾期需求，不可確認')
            if not result['rows']:
                raise ValueError('沒有可確認的設備排程')
            _assert_schedule_rows_unlocked(
                result['rows'],
                plan.process,
            )
            for row in result['rows']:
                schedule_id = row.get('schedule_id')

                if schedule_id:
                    schedule = PMPMachineSchedule.objects.select_for_update().get(pk=schedule_id,
                        task__demand__plan=plan, status=PMPMachineSchedule.Status.DRAFT, )

                    if schedule.is_locked:
                        raise ValueError(f'排程 #{schedule_id} 已鎖定，不可確認修改')

                    schedule.task_id = row['task_id']
                    schedule.allocation_id = row['allocation_id']
                    schedule.machine_text = row['machine_text']
                    schedule.model_text = row['model_text']
                    schedule.prod_date = row['prod_date']
                    schedule.sequence = row['sequence']
                    schedule.qty_int = row['qty_int']
                    schedule.production_minutes = row['production_minutes']
                    schedule.changeover_minutes = row['changeover_minutes']
                    schedule.status = PMPMachineSchedule.Status.CONFIRMED
                    schedule.save()

                else:
                    PMPMachineSchedule.objects.create(task_id=row['task_id'],
                        allocation_id=row['allocation_id'], machine_text=row['machine_text'],
                        model_text=row['model_text'], prod_date=row['prod_date'],
                        sequence=row['sequence'], qty_int=row['qty_int'],
                        production_minutes=row['production_minutes'],
                        changeover_minutes=row['changeover_minutes'],
                        status=PMPMachineSchedule.Status.CONFIRMED, )
            plan.status = PMPPlan.Status.CONFIRMED
            plan.save(update_fields=['status', 'updated_at'])
        return JsonResponse({'ok': True, 'created': len(result['rows'])})
    except (KeyError, ValueError, TypeError, PMPPlan.DoesNotExist, signing.BadSignature, signing.SignatureExpired) as exc:
        return _error(exc)


@login_required
@require_GET
def pmp_machine_matrix(request, plan_id):
    """Read-only confirmed machine schedule; preview uses machine-preview."""
    try:
        plan = PMPPlan.objects.get(pk=plan_id)
        qs = PMPMachineSchedule.objects.filter(task__demand__plan=plan).select_related(
            'task__demand').order_by('machine_text', 'prod_date', 'sequence', 'pk')
        rows = [{
            'task_id': r.task_id, 'allocation_id': r.allocation_id,
            'wd': r.task.demand.work_order_no, 'part': r.task.part_no,
            'size': r.task.size_text, 'model_text': r.model_text,
            'plan_text': f'{r.task.demand.work_order_no} / PART {r.task.part_no} / {r.task.size_text}',
            'machine_text': r.machine_text, 'prod_date': r.prod_date.isoformat(),
            'sequence': r.sequence, 'qty_int': r.qty_int,
            'production_minutes': r.production_minutes,
            'changeover_minutes': r.changeover_minutes,
        } for r in qs]
        _enrich_machine_matrix_rows(rows)
        return JsonResponse({'ok': True, 'rows': rows,
            'scheduled_qty': sum(r['qty_int'] for r in rows),
            'demand_qty': sum(PMPProcessTask.objects.filter(demand__plan=plan)
                              .values_list('qty_int', flat=True)),
            'gaps': [], 'due_shortages': [],
            'calendar': {d: _calendar_minutes(date.fromisoformat(d))
                         for d in sorted({r['prod_date'] for r in rows})},
            'calendar_details': _calendar_display(_calendar_span([date.fromisoformat(r['prod_date']) for r in rows]))})
    except PMPPlan.DoesNotExist:
        return _error(ValueError('PMP 計劃不存在'))


@login_required
@require_POST
def pmp_set_earliest_start(request, plan_id):
    """Manually override one source demand's earliest start; keep deadline unchanged."""
    try:
        data = _json(request)
        due_id = int(data['due_id'])
        new_date = parse_date(str(data['earliest_start_date']))
        if not new_date:
            raise ValueError('最早上線期格式錯誤')
        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)
            if plan.status != PMPPlan.Status.DRAFT:
                raise ValueError('只能修改 DRAFT PLAN')
            due = PMPDemandDue.objects.select_for_update().get(
                pk=due_id, detail__demand__plan=plan)
            if new_date > due.source_date:
                raise ValueError('最早上線期不可晚於 DAILY PLAN 需求日期')
            if PMPMachineSchedule.objects.filter(task__source_due=due).exists():
                raise ValueError('已有設備排程，請先解除排程')
            due.earliest_start_date = new_date
            due.save(update_fields=['earliest_start_date'])
        return JsonResponse({'ok': True, 'earliest_start_date': new_date.isoformat()})
    except (ValueError, TypeError, KeyError, PMPPlan.DoesNotExist, PMPDemandDue.DoesNotExist) as exc:
        return _error(exc)










def _global_reschedule_snapshot(plan):
    """取得同 PROCESS 的全局排程快照；不修改資料庫。"""
    schedules = list(
        PMPMachineSchedule.objects.filter(
            status=PMPMachineSchedule.Status.CONFIRMED,
            task__demand__plan__process=plan.process,
            task__demand__plan__status=PMPPlan.Status.CONFIRMED,
        ).select_related(
            'task__demand__plan',
            'task__source_due',
            'allocation',
        ).order_by(
            'machine_text', 'prod_date', 'sequence', 'pk'
        )
    )

    locked_rows = []
    movable_rows = []
    machine_dates = {
        (row.machine_text, row.prod_date)
        for row in schedules
    }

    global_locked = _locked_machine_dates(
        plan.process,
        machine_dates,
    )

    for row in schedules:
        item = {
            'schedule_id': row.pk,
            'plan_id': row.task.demand.plan_id,
            'task_id': row.task_id,
            'allocation_id': row.allocation_id,
            'machine_text': row.machine_text,
            'model_text': row.model_text,
            'prod_date': row.prod_date.isoformat(),
            'sequence': row.sequence,
            'qty_int': row.qty_int,
            'production_minutes': row.production_minutes,
            'changeover_minutes': row.changeover_minutes,
            'is_locked': row.is_locked,
            'global_date_locked': (
                row.machine_text, row.prod_date
            ) in global_locked,
        }

        # 已有排程落在全局鎖定日期，也必須固定保留。
        if row.is_locked or item['global_date_locked']:
            locked_rows.append(item)
        else:
            movable_rows.append(item)

    return {
        'process': plan.process,
        'target_plan_id': plan.pk,
        'locked_rows': locked_rows,
        'movable_rows': movable_rows,
        'schedule_count': len(schedules),
    }



@login_required
@require_POST
def pmp_machine_schedule_lock_set(request, schedule_id):
    """鎖定或解除單筆已確認的設備排程。"""
    try:
        data = _json(request)
        is_locked = data.get('is_locked')

        if not isinstance(is_locked, bool):
            raise ValueError('is_locked 必須是 true 或 false')

        with transaction.atomic():
            schedule = PMPMachineSchedule.objects.select_for_update().select_related(
                'task__demand__plan'
            ).get(
                pk=schedule_id,
                status=PMPMachineSchedule.Status.CONFIRMED,
                task__demand__plan__status=PMPPlan.Status.CONFIRMED,
            )

            schedule.is_locked = is_locked
            schedule.locked_by = request.user if is_locked else None
            schedule.locked_at = timezone.now() if is_locked else None
            schedule.save(update_fields=[
                'is_locked', 'locked_by', 'locked_at',
            ])

        return JsonResponse({
            'ok': True,
            'schedule_id': schedule.pk,
            'is_locked': schedule.is_locked,
            'locked_by': schedule.locked_by.get_username()
                if schedule.locked_by else '',
            'locked_at': schedule.locked_at.isoformat()
                if schedule.locked_at else None,
        })
    except PMPMachineSchedule.DoesNotExist:
        return _error(ValueError('找不到已確認的設備排程'))
    except (KeyError, ValueError, TypeError) as exc:
        return _error(exc)
@login_required
@require_GET
def pmp_process_demand_report(request):
    """Read-only report of process pieces from confirmed Daily Plan allocations."""
    try:
        from collections import defaultdict
        from .models.models_base import Factory
        from .models.models_daily_production import DailyPlanItemSource
        from .models.models_pki01 import work_order

        if request.GET.get('options') == '1':
            processes = sorted(set(mc_parts.objects.filter(used_bool=True).values_list('type_text', flat=True)))
            factories = list(Factory.objects.filter(belong_text='PKI', used_bool=True).order_by('name').values_list('name', flat=True))
            return JsonResponse({'ok': True, 'processes': processes, 'factories': factories})

        process = (request.GET.get('process') or '').strip()
        date_from = parse_date(request.GET.get('date_from') or '')
        date_to = parse_date(request.GET.get('date_to') or '')
        if not date_from or not date_to:
            raise ValueError('請輸入 PLAN DATE FROM 和 PLAN DATE TO')
        if date_from > date_to:
            raise ValueError('PLAN DATE FROM 不可晚於 PLAN DATE TO')
        if (date_to - date_from).days > 730:
            raise ValueError('日期範圍不可超過 730 天')

        allowed = set(Factory.objects.filter(belong_text='PKI', used_bool=True).values_list('name', flat=True))
        requested = [x for x in request.GET.getlist('fty') if x in allowed]
        selected = set(requested) if requested else allowed
        Source = _source_model()
        allocations = list(Source.objects.filter(
            plan_date__gte=date_from, plan_date__lte=date_to, qty_int__gt=0,
            item__plan__status='CONFIRMED'
        ).select_related('item').order_by('plan_date', 'id'))

        item_ids = {a.item_id for a in allocations}
        links = DailyPlanItemSource.objects.filter(item_id__in=item_ids).values_list('item_id', 'work_order_id')
        item_wo, wo_ids = defaultdict(set), set()
        for item_id, wo_id in links:
            item_wo[item_id].add(wo_id)
            wo_ids.add(wo_id)
        wo_factory = dict(work_order.objects.filter(
            id__in=wo_ids, ftyname_text__in=selected
        ).values_list('id', 'ftyname_text'))
        item_fty = defaultdict(set)
        for item_id, ids in item_wo.items():
            for wo_id in ids:
                if wo_id in wo_factory:
                    item_fty[item_id].add(wo_factory[wo_id])

        parts = list(mc_parts.objects.filter(used_bool=True).values('id', 'type_text', 'style_text', 'part', 'pcs_int'))
        model_map = defaultdict(set)
        for d in mc_parts_detail.objects.filter(
            part_id__in=[p['id'] for p in parts]
        ).values('part_id', 'size_text', 'length_text', 'model_text__name_text'):
            model_map[(d['part_id'], d['size_text'])].add((d['model_text__name_text'] or '', d['length_text'] or ''))
        part_map = defaultdict(list)
        for p in parts:
            if not process or p['type_text'] == process:
                part_map[(p['type_text'], p['style_text'])].append(p)

        rows, plan_qty_by_item = [], {}
        for a in allocations:
            item = a.item
            ftys = item_fty.get(item.id, set())
            if not ftys:
                continue
            for (proc, style), style_parts in part_map.items():
                if style != item.ftystyle_text:
                    continue
                for part in style_parts:
                    models = sorted(model_map.get((part['id'], item.size_text), set())) or [('', '')]
                    qty = int(a.qty_int or 0) * max(0, int(part['pcs_int'] or 0))
                    for fty in sorted(ftys):
                        for model, length in models:
                            rows.append({
                                'process': proc, 'fty': fty, 'pc_group': item.group_text or '',
                                'group': item.actual_group_text or '', 'plan_date': a.plan_date.isoformat(),
                                'wd': item.work_order_no or '', 'style': item.ftystyle_text or '',
                                'base': item.Similar_text or '', 'size': item.size_text or '',
                                'plan_qty': int(a.qty_int or 0), 'part': part['part'] or '',
                                'zippers': int(part['pcs_int'] or 0), 'length': length,
                                'model': model, 'qty': qty,
                            })
                plan_qty_by_item[item.id] = int(item.planqty_int or 0)

        rows.sort(key=lambda r: (r['plan_date'], r['process'], r['fty'], r['wd'], r['style'], r['size'], r['model']))
        daily = defaultdict(int)
        for row in rows:
            daily[parse_date(row['plan_date'])] += row['qty']
        values = list(daily.values())
        return JsonResponse({'ok': True, 'rows': rows, 'summary': {
            'plan_qty': sum(plan_qty_by_item.values()),
            'process_pcs': sum(r['qty'] for r in rows),
            'daily_avg': round(sum(values) / len(values), 2) if values else 0,
            'daily_max': max(values) if values else 0,
            'daily_min': min(values) if values else 0,
        }})
    except (ValueError, TypeError) as exc:
        return _error(exc)
