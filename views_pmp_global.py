"""PMP global machine rescheduling views."""
import json
from django.db import transaction
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Q
from django.http import JsonResponse
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST

from django.core import signing
from .models.models_pmp import (
    PMPPlan,
    PMPProcessTask,
    PMPDailyAllocation,
    PMPMachineSchedule,
    PMPMachineDateLock,
)
from .models.models_machines import mc_list

# 沿用原本 PMP 的共用工具，不複製另一份實作。
from .views_pmp import (_json, _error, _calendar_minutes, _calendar_display,
                       _calendar_span, _minutes, _locked_machine_dates,
                       _global_reschedule_snapshot, )
def _validate_global_reschedule_inputs(plan):
    """驗證同 PROCESS 所有已確認 PLAN 的完整需求。"""
    machines = list(
        mc_list.objects.filter(
            type_text=plan.process,
            is_active=True,
        ).prefetch_related('model_text').order_by('mc_name_text', 'pk')
    )
    if not machines:
        raise ValueError(f'{plan.process} 沒有可用設備')

    machine_names = [m.mc_name_text for m in machines]
    if any(not name for name in machine_names) or len(machine_names) != len(set(machine_names)):
        raise ValueError(f'{plan.process} 的設備名稱有空值或重複')

    compatible = {
        m.mc_name_text: {model.name_text for model in m.model_text.all()}
        for m in machines
    }

    plans = list(
        PMPPlan.objects.filter(
            process=plan.process,
            status=PMPPlan.Status.CONFIRMED,
        ).order_by('pk')
    )
    if not plans:
        raise ValueError('此 PROCESS 沒有已確認的 PLAN')

    tasks = list(
        PMPProcessTask.objects.filter(
            demand__plan__in=plans,
        ).select_related(
            'demand__plan', 'source_due',
        ).order_by(
            'demand__plan_id', 'source_sequence', 'part_no', 'pk',
        )
    )
    if not tasks:
        raise ValueError('已確認的 PLAN 沒有加工任務')

    task_ids = [task.pk for task in tasks]

    allocation_map = defaultdict(list)
    for allocation in PMPDailyAllocation.objects.filter(
        task_id__in=task_ids
    ).order_by('task_id', 'prod_date', 'pk'):
        allocation_map[allocation.task_id].append(allocation)

    for task in tasks:
        task_plan = task.demand.plan

        if not task.source_due_id:
            raise ValueError(f'TASK #{task.pk} 缺少來源交期')

        earliest = task.source_due.earliest_start_date or task_plan.start_date
        if task.source_due.due_date < earliest:
            raise ValueError(f'TASK #{task.pk} 的交期早於最早開工日期')

        if task.qty_int <= 0 or task.takt_seconds <= 0:
            raise ValueError(f'TASK #{task.pk} 的數量或加工秒數不正確')

        if task.source_due.qty_int * task.pcs_per_garment != task.qty_int:
            raise ValueError(f'TASK #{task.pk} 的來源數量與加工數量不一致')

        if not any(
            task.model_text in models
            for models in compatible.values()
        ):
            raise ValueError(
                f'TASK #{task.pk} 的 MODEL {task.model_text} 沒有相容設備'
            )

        if not allocation_map.get(task.pk):
            raise ValueError(
                f'TASK #{task.pk} 沒有 DAILY ALLOCATION，請檢查 PLAN Confirm'
            )

    snapshot = _global_reschedule_snapshot(plan)

    confirmed_tasks = {task.pk: task for task in tasks}

    for row in snapshot['locked_rows'] + snapshot['movable_rows']:
        task = confirmed_tasks.get(row['task_id'])

        if task is None:
            raise ValueError(
                f"既有排程 #{row['schedule_id']} 不屬於目前已確認的 PLAN"
            )

        if task.model_text != row['model_text']:
            raise ValueError(
                f"既有排程 #{row['schedule_id']} 的 MODEL 與 TASK 不一致"
            )

        if row['machine_text'] not in compatible:
            raise ValueError(
                f"既有排程 #{row['schedule_id']} 使用了不屬於 "
                f"{plan.process} 的設備"
            )

        if task.model_text not in compatible[row['machine_text']]:
            raise ValueError(
                f"既有排程 #{row['schedule_id']} 的設備不支援 "
                f"MODEL {task.model_text}"
            )

    return {
        'machines': machine_names,
        'compatible': compatible,
        'plans': plans,
        'tasks': tasks,
        'allocation_map': allocation_map,
        'snapshot': snapshot,
    }
def _global_machine_day_capacity(process, machine_text, prod_date, scheduled_rows, compatible,
                                 changeover_minutes, ):
    """計算指定設備、日期的剩餘工時；不修改資料庫。"""
    if machine_text not in compatible:
        raise ValueError(f'找不到設備：{machine_text}')

    day_limit = _calendar_minutes(prod_date)
    if day_limit <= 0:
        return {'machine_text': machine_text, 'prod_date': prod_date.isoformat(),
                'available_minutes': 0, 'used_minutes': 0, 'remaining_minutes': 0,
                'last_model': None, }

    rows = sorted([row for row in scheduled_rows if row['machine_text'] == machine_text and row[
        'prod_date'] == prod_date.isoformat()],
                  key=lambda row: (row['sequence'], row.get('schedule_id') or 0), )

    used_minutes = 0
    last_model = None

    for row in rows:
        qty = int(row['qty_int'])
        model = row['model_text']

        if qty <= 0:
            raise ValueError(f'{machine_text} {prod_date} 存在無效排程數量')

        if model not in compatible[machine_text]:
            raise ValueError(f'{machine_text} 不支援 MODEL {model}')

        # 重新計算加工時間，避免依賴舊排程可能過期的分鐘數。
        task = row.get('_task')
        if task is not None:
            production_minutes = _minutes(qty, task.takt_seconds)
        else:
            production_minutes = int(row['production_minutes'])

        # 以日期內實際順序重新計算換模時間。
        actual_changeover = (
            changeover_minutes if last_model is not None and last_model != model else 0)

        used_minutes += production_minutes + actual_changeover
        last_model = model

    return {'machine_text': machine_text, 'prod_date': prod_date.isoformat(),
            'available_minutes': day_limit, 'used_minutes': used_minutes,
            'remaining_minutes': max(0, day_limit - used_minutes),
            'over_capacity_minutes': max(0, used_minutes - day_limit), 'last_model': last_model, }
def _global_reschedule_jobs(plan, snapshot=None, inputs=None):
    """所有已確認 PLAN 的完整 TASK；只保留固定排程數量。"""
    from collections import defaultdict

    inputs = inputs or _validate_global_reschedule_inputs(plan)
    snapshot = snapshot or inputs['snapshot']

    tasks = inputs['tasks']
    allocation_map = inputs['allocation_map']

    fixed_by_task = defaultdict(list)

    # 只有真正固定的排程保留；其他舊排程全部重新計算。
    for row in snapshot['locked_rows']:
        fixed_by_task[row['task_id']].append(row)

    jobs = []

    for task in tasks:
        allocations = allocation_map[task.pk]
        allocation = allocations[0]

        fixed_qty = 0

        for row in fixed_by_task.get(task.pk, []):
            fixed_qty += int(row['qty_int'])

            jobs.append({
                'kind': 'EXISTING',
                'schedule_id': row['schedule_id'],
                'plan_id': task.demand.plan_id,
                'task_id': task.pk,
                'allocation_id': row['allocation_id'],
                'source_sequence': task.source_sequence,
                'part_no': task.part_no,
                'machine_text': row['machine_text'],
                'model_text': row['model_text'],
                'prod_date': row['prod_date'],
                'sequence': row['sequence'],
                'qty_int': row['qty_int'],
                'production_minutes': row['production_minutes'],
                'changeover_minutes': row['changeover_minutes'],
                'due_date': task.source_due.due_date.isoformat(),
                'is_fixed': True,
                '_task': task,
            })

        if fixed_qty > task.qty_int:
            raise ValueError(
                f'TASK #{task.pk} 的固定排程量 {fixed_qty} '
                f'超過需求量 {task.qty_int}'
            )

        remaining_qty = task.qty_int - fixed_qty

        if remaining_qty > 0:
            jobs.append({
                'kind': 'NEW',
                'schedule_id': None,
                'plan_id': task.demand.plan_id,
                'task_id': task.pk,
                'allocation_id': allocation.pk,
                'source_sequence': task.source_sequence,
                'part_no': task.part_no,
                'machine_text': None,
                'model_text': task.model_text,
                'prod_date': None,
                'sequence': None,
                'qty_int': remaining_qty,
                'production_minutes': _minutes(
                    remaining_qty, task.takt_seconds,
                ),
                'changeover_minutes': 0,
                'due_date': task.source_due.due_date.isoformat(),
                'is_fixed': False,
                '_task': task,
            })

    jobs.sort(
        key=lambda job: (
            not job['is_fixed'],
            job['plan_id'],
            job['source_sequence'],
            job['due_date'],
            job['part_no'],
            job['schedule_id'] or 0,
        )
    )

    return jobs
def _global_reschedule_candidates(plan, job, machines, compatible, locked_pairs,
                                  earliest_after=None, ):
    """產生任務可用的設備與日期；不修改資料庫。"""
    task = job['_task']
    due_date = task.source_due.due_date

    task_plan = task.demand.plan

    # 每個 TASK 使用自己 PLAN 的開始日期，不使用目前選中的 PLAN。
    earliest_date = task_plan.start_date

    if task.source_due.earliest_start_date:
        earliest_date = max(
            earliest_date,
            task.source_due.earliest_start_date,
        )

    if task.source_due.earliest_start_date:
        earliest_date = max(earliest_date, task.source_due.earliest_start_date, )
    # 後續來源順序不得早於前一順序的完成日期。
    if earliest_after is not None:
        earliest_date = max(earliest_date, earliest_after)

    if due_date < earliest_date:
        return []

    candidates = []
    day = earliest_date

    while day <= due_date:
        if _calendar_minutes(day) > 0:
            for machine in machines:
                machine_name = machine.mc_name_text

                if task.model_text not in compatible.get(machine_name, set()):
                    continue

                if (machine_name, day) in locked_pairs:
                    continue

                candidates.append(
                    {'machine_text': machine_name, 'prod_date': day, 'model_text': task.model_text,
                     'task_id': task.pk, 'qty_int': job['qty_int'], 'due_date': due_date,
                     'source_sequence': task.source_sequence, 'part_no': task.part_no, })

        day += timedelta(days=1)

    # 優先較早日期，再按設備名稱，讓結果具可重現性。
    candidates.sort(key=lambda row: (row['prod_date'], row['machine_text'], row['source_sequence'],
                                     row['part_no'],))
    return candidates
def _global_allocate_job(plan, job, candidates, scheduled_rows, compatible, changeover_minutes, ):
    """將一筆任務分配到候選設備日期；不寫入資料庫。"""
    task = job['_task']
    remaining_qty = int(job['qty_int'])
    if remaining_qty <= 0:
        raise ValueError(f'TASK #{task.pk} 加工數量必須大於零')

    result = []
    day_cache = {}
    candidates = sorted(candidates, key=lambda row: (row['prod_date'], row['machine_text']), )

    for candidate in candidates:
        if remaining_qty <= 0:
            break

        machine = candidate['machine_text']
        day = candidate['prod_date']
        key = (machine, day)

        # 只計算當前設備與日期的既有及已分配排程。
        day_rows = [row for row in scheduled_rows + result if
                    row['machine_text'] == machine and row['prod_date'] == day.isoformat()]

        capacity = _global_machine_day_capacity(plan.process, machine, day, day_rows, compatible,
                                                changeover_minutes, )
        if capacity.get('over_capacity_minutes', 0):
            continue

        available = capacity['remaining_minutes']
        if available <= 0:
            continue

        # 剩餘工時已扣除目前排程的加工及換模時間。
        last_model = capacity['last_model']
        changeover = (
            changeover_minutes if last_model is not None and last_model != task.model_text else 0)

        free_minutes = available - changeover
        if free_minutes <= 0:
            continue

        max_qty = free_minutes * 60 // task.takt_seconds
        qty = min(remaining_qty, max_qty)
        if qty <= 0:
            continue

        production_minutes = _minutes(qty, task.takt_seconds)
        if production_minutes + changeover > available:
            continue

        existing_sequence = [int(row['sequence']) for row in day_rows]
        sequence = max(existing_sequence, default=0) + 1

        result.append(
            {'kind': job['kind'], 'schedule_id': job.get('schedule_id'), 'plan_id': job['plan_id'],
             'task_id': task.pk, 'allocation_id': job['allocation_id'], 'machine_text': machine,
             'model_text': task.model_text, 'prod_date': day.isoformat(), 'sequence': sequence,
             'qty_int': qty, 'production_minutes': production_minutes,
             'changeover_minutes': changeover, 'due_date': task.source_due.due_date.isoformat(),
             'source_sequence': task.source_sequence, 'part_no': task.part_no, 'is_fixed': False,
             '_task': task, })

        remaining_qty -= qty

    if remaining_qty:
        return {'ok': False, 'task_id': task.pk, 'unallocated_qty': remaining_qty, 'rows': result, }

    return {'ok': True, 'task_id': task.pk, 'unallocated_qty': 0, 'rows': result, }
def _global_reschedule_fixed_rows(plan, jobs, compatible):
    """初始化固定排程及每日產能基準；不修改資料庫。"""
    fixed_rows = [job for job in jobs if job['kind'] == 'EXISTING' and job['is_fixed']]

    by_machine_day = defaultdict(list)
    for row in fixed_rows:
        machine = row['machine_text']
        day = row['prod_date']
        model = row['model_text']
        qty = int(row['qty_int'])

        if machine not in compatible:
            raise ValueError(f"固定排程 #{row['schedule_id']} 使用未知設備 {machine}")

        if model not in compatible[machine]:
            raise ValueError(f"固定排程 #{row['schedule_id']} 的設備不支援 {model}")

        if qty <= 0:
            raise ValueError(f"固定排程 #{row['schedule_id']} 數量不正確")

        task = row['_task']
        if task.source_due_id and date.fromisoformat(day) > task.source_due.due_date:
            raise ValueError(f"固定排程 #{row['schedule_id']} 已超過交期")

        by_machine_day[(machine, day)].append(row)

    # 固定排程不能移動；如果本身已超過每日產能，直接阻止預覽。
    capacity_summary = []
    for (machine, day_text), rows in sorted(by_machine_day.items()):
        day = date.fromisoformat(day_text)
        capacity = _global_machine_day_capacity(plan.process, machine, day, rows, compatible,
                                                int(Decimal(plan.mold_change_hours) * 60), )

        if capacity.get('over_capacity_minutes', 0):
            raise ValueError(f'{machine} {day} 固定排程超出產能 '
                             f'{capacity["over_capacity_minutes"]} 分鐘')

        capacity_summary.append(capacity)

    return {'fixed_rows': fixed_rows, 'scheduled_rows': list(fixed_rows),
            'capacity_summary': capacity_summary, }
def _validate_global_reschedule_rows(plan, jobs, rows, compatible):
    """驗證全局排程結果；不修改資料庫。"""
    from collections import Counter, defaultdict
    job_by_key = {(job['kind'], job['task_id'], job.get('schedule_id')): job for job in jobs}

    fixed_ids = {job['schedule_id'] for job in jobs if
                 job['kind'] == 'EXISTING' and job['is_fixed']}
    seen_fixed = set()
    qty_by_task = Counter()
    by_machine_day = defaultdict(list)
    normalized = []
    locked_pairs = set(PMPMachineDateLock.objects.filter(
        process=plan.process, is_locked=True,
        machine_text__in={str(row.get('machine_text') or '') for row in rows},
        prod_date__in={parse_date(str(row.get('prod_date') or '')) for row in rows
                       if parse_date(str(row.get('prod_date') or ''))},
    ).values_list('machine_text', 'prod_date'))

    # 驗證每筆排程，並確認固定排程未被移動或修改。
    for index, row in enumerate(rows, start=1):
        try:
            task_id = int(row['task_id'])
            machine = str(row['machine_text'])
            day = parse_date(str(row['prod_date']))
            qty = int(row['qty_int'])
            schedule_id = row.get('schedule_id')
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'第 {index} 筆全局排程格式不正確') from exc

        if not day or qty <= 0:
            raise ValueError(f'第 {index} 筆排程日期或數量不正確')

        task = row.get('_task')
        if task is None or task.pk != task_id:
            raise ValueError(f'第 {index} 筆排程缺少正確的 TASK')

        if machine not in compatible:
            raise ValueError(f'設備不存在：{machine}')

        if task.model_text not in compatible[machine]:
            raise ValueError(f'TASK #{task_id} 的設備 {machine} 不支援 MODEL {task.model_text}')

        task_plan = task.demand.plan

        if row.get('kind') == 'NEW':
            earliest = (
                task.source_due.earliest_start_date
                or task_plan.start_date
            )

            if day < earliest:
                raise ValueError(
                    f'TASK #{task_id} 早於 PLAN 最早開工日期 {earliest}'
                )

        if not task.source_due_id or day > task.source_due.due_date:
            raise ValueError(f'TASK #{task_id} 缺少有效交期或已逾期')

        if (machine, day) in locked_pairs:
            # 只有原本就在全局鎖定日期的舊排程可保留。
            if not (row.get('kind') == 'EXISTING' and schedule_id and schedule_id in fixed_ids and
                    row['prod_date'] == day.isoformat()):
                raise ValueError(f'{machine} {day} 是全局鎖定日期')

        if row.get('kind') == 'EXISTING' and schedule_id in fixed_ids:
            original = next(job for job in jobs if
                            job['kind'] == 'EXISTING' and job['schedule_id'] == schedule_id)
            if (machine != original['machine_text'] or day.isoformat() != original[
                'prod_date'] or qty != original['qty_int'] or row['allocation_id'] != original[
                'allocation_id'] or row['task_id'] != original['task_id']):
                raise ValueError(f'固定排程 #{schedule_id} 不可更改')
            seen_fixed.add(schedule_id)

        qty_by_task[task_id] += qty
        normalized.append(row)
        by_machine_day[(machine, day)].append(row)

    if seen_fixed != fixed_ids:
        raise ValueError('全局排程缺少固定排程，或固定排程被移除')

    # 每個 TASK 的固定排程 + 新排程，必須等於完整需求量。
    expected_qty = Counter()
    actual_qty = Counter()

    for job in jobs:
        expected_qty[job['task_id']] += int(job['qty_int'])

    for row in normalized:
        if row.get('kind') not in ('EXISTING', 'NEW'):
            raise ValueError('未知的全局排程類型')

        actual_qty[row['task_id']] += int(row['qty_int'])

    for task_id, required_qty in expected_qty.items():
        if actual_qty[task_id] != required_qty:
            raise ValueError(
                f'TASK #{task_id} 排程量 {actual_qty[task_id]} '
                f'與需求量 {required_qty} 不一致'
            )

    changeover_minutes = int(Decimal(plan.mold_change_hours) * 60)
    capacity_summary = []

    for (machine, day), day_rows in sorted(by_machine_day.items()):
        ordered = sorted(day_rows, key=lambda row: (int(row.get('sequence') or 0),
                                                    row.get('schedule_id') or 0, row['task_id'],), )

        used_minutes = 0
        previous_model = None

        for row in ordered:
            task = row['_task']
            production_minutes = _minutes(int(row['qty_int']), task.takt_seconds, )
            changeover = (
                changeover_minutes if previous_model is not None and previous_model != row[
                    'model_text'] else 0)
            used_minutes += production_minutes + changeover
            previous_model = row['model_text']

        limit = _calendar_minutes(day)
        if used_minutes > limit:
            raise ValueError(f'{machine} {day} 超出每日產能 '
                             f'{used_minutes - limit} 分鐘')

        capacity_summary.append(
            {'machine_text': machine, 'prod_date': day.isoformat(), 'available_minutes': limit,
             'used_minutes': used_minutes, 'remaining_minutes': limit - used_minutes, })

    return {'ok': True, 'rows': normalized, 'capacity_summary': capacity_summary,
            'scheduled_qty': sum(int(row['qty_int']) for row in normalized), }
def _validate_global_source_order(rows):
    """驗證同一來源順序的任務是否符合先後次序，不修改資料庫。"""
    from collections import defaultdict
    # 先按 PLAN、來源順序及 PART 分組。
    by_plan_sequence = defaultdict(list)
    for row in rows:
        task = row.get('_task')
        if task is None:
            raise ValueError('排程缺少 TASK，無法驗證來源順序')
        if not task.demand.plan.source_order_date_required:
            continue
        by_plan_sequence[(row['plan_id'], task.source_sequence)].append(row)

    # 同一來源順序內的不同 PART，依日期、設備及序號排序。
    stage_finish = {}
    for key, stage_rows in by_plan_sequence.items():
        stage_rows.sort(
            key=lambda row: (row['prod_date'], row['machine_text'], int(row.get('sequence') or 0),))

        finish = max(date.fromisoformat(row['prod_date']) for row in stage_rows)
        stage_finish[key] = finish

    # 後續來源順序不得早於前一來源順序的完成日期。
    by_plan = defaultdict(list)
    for (plan_id, source_sequence), finish in stage_finish.items():
        by_plan[plan_id].append((source_sequence, finish))

    for plan_id, stages in by_plan.items():
        stages.sort(key=lambda item: item[0])

        previous_sequence = None
        previous_finish = None

        for source_sequence, finish in stages:
            if (
                    previous_finish is not None and source_sequence > previous_sequence and
                    finish < previous_finish):
                raise ValueError(f'PLAN #{plan_id} 的來源順序不正確：'
                                 f'SEQUENCE {source_sequence} 的完成日期 '
                                 f'早於前一順序')

            previous_sequence = source_sequence
            previous_finish = max(previous_finish or finish, finish)

    return True
def _global_reschedule_search(plan):
    """全局排程記憶體試排；任何失敗都不寫入資料庫。"""
    inputs = _validate_global_reschedule_inputs(plan)
    snapshot = inputs['snapshot']
    jobs = _global_reschedule_jobs(plan, snapshot, inputs)

    machines = list(
        mc_list.objects.filter(type_text=plan.process, is_active=True).prefetch_related('model_text').order_by(
            'mc_name_text', 'pk'))
    compatible = {machine.mc_name_text: {model.name_text for model in machine.model_text.all()} for
                  machine in machines}

    fixed = _global_reschedule_fixed_rows(plan, jobs, compatible)
    scheduled_rows = list(fixed['scheduled_rows'])

    locked_pairs = set(
        PMPMachineDateLock.objects.filter(process=plan.process, is_locked=True, ).values_list(
            'machine_text', 'prod_date'))

    changeover_minutes = int(Decimal(plan.mold_change_hours) * 60)

    movable_jobs = [job for job in jobs if not job['is_fixed']]
    movable_jobs.sort(
        key=lambda job: (job['plan_id'], job['source_sequence'], job['due_date'] or '9999-12-31',
                         job['part_no'], job['schedule_id'] or 0,))

    for job in movable_jobs:
        task_plan = job['_task'].demand.plan
        earliest_after = None

        # 依照各 PLAN 的設定決定是否限制來源順序。
        if task_plan.source_order_date_required:
            previous_dates = [date.fromisoformat(row['prod_date']) for row in scheduled_rows if
                row['plan_id'] == job['plan_id'] and row['source_sequence'] < job[
                    'source_sequence'] and row.get('prod_date')]
            earliest_after = max(previous_dates) if previous_dates else None

        # 找出可用設備及日期。
        candidates = _global_reschedule_candidates(plan, job, machines, compatible, locked_pairs,
            earliest_after=earliest_after, )

        if not candidates:
            raise ValueError(f"TASK #{job['task_id']} 沒有可用的設備日期")

        # 實際分配加工數量。
        allocation = _global_allocate_job(plan, job, candidates, scheduled_rows, compatible,
            changeover_minutes, )

        if not allocation['ok']:
            raise ValueError(f"TASK #{job['task_id']} 無法完成試排，"
                             f"尚有 {allocation['unallocated_qty']} PCS 未安排")

        # 多筆拆分排程只保留第一筆原有 ID。
        allocated_rows = allocation['rows']

        for index, row in enumerate(allocated_rows):
            if index > 0:
                row['schedule_id'] = None

        # 將新排程加入結果，供下一個 TASK 計算產能及順序。
        scheduled_rows.extend(allocated_rows)

    validated = _validate_global_reschedule_rows(plan, jobs, scheduled_rows, compatible, )

    validated = _validate_global_reschedule_rows(plan, jobs, scheduled_rows, compatible, )
    _validate_global_source_order(validated['rows'])

    public_rows = [{key: value for key, value in row.items() if key != '_task'} for row in
                   validated['rows']]

    return {'ok': True, 'preview_ready': True, 'process': plan.process, 'target_plan_id': plan.pk,
            'existing_schedule_count': snapshot['schedule_count'],
            'fixed_count': len(fixed['fixed_rows']), 'movable_count': len(movable_jobs),
            'row_count': len(public_rows), 'scheduled_qty': validated['scheduled_qty'],
            'rows': public_rows, 'capacity_summary': validated['capacity_summary'],
            'message': '全局試排及驗證完成；尚未寫入資料庫。', }
@login_required
@require_GET
def pmp_global_reschedule_preview(request, plan_id):
    """全局排程記憶體試排；不寫入資料庫。"""
    try:
        plan = PMPPlan.objects.get(pk=plan_id)

        if plan.status != PMPPlan.Status.CONFIRMED:
            raise ValueError('只有 CONFIRMED PLAN 可以發起全局重新排程')

        result = _global_reschedule_search(plan)

        result['preview_token'] = signing.dumps(result, salt='pmp-global-reschedule',
                                                compress=True, )

        return JsonResponse(result)

    except (PMPPlan.DoesNotExist, ValueError, TypeError,) as exc:
        return _error(exc)
@login_required
@require_POST
def pmp_global_reschedule_confirm(request, plan_id):
    """驗證全局試排結果，通過後才正式寫入。"""
    try:
        data = json.loads(request.body or b'{}')
        token = data.get('preview_token')

        if not token:
            raise ValueError('缺少 preview_token，請重新試排')

        try:
            preview = signing.loads(token, salt='pmp-global-reschedule', max_age=1800, )
        except signing.SignatureExpired as exc:
            raise ValueError('預覽已超過 30 分鐘，請重新試排') from exc
        except signing.BadSignature as exc:
            raise ValueError('預覽簽章無效，請重新試排') from exc

        if preview.get('target_plan_id') != plan_id:
            raise ValueError('預覽與目前 PLAN 不一致')

        with transaction.atomic():
            plan = PMPPlan.objects.select_for_update().get(pk=plan_id)

            if plan.status != PMPPlan.Status.CONFIRMED:
                raise ValueError('只有 CONFIRMED PLAN 可以確認全局重新排程')

            # 重新試排，防止預覽後設備、產能、鎖定或排程資料已改變。
            current = _global_reschedule_search(plan)

            if (current.get('rows') != preview.get('rows') or current.get(
                    'capacity_summary') != preview.get('capacity_summary') or current.get(
                'target_plan_id') != plan_id):
                raise ValueError('資料已變更，請重新試排後再確認')

            rows = current['rows']

            # 只有固定排程可以保留原有 schedule_id。
            fixed_ids = {
                row['schedule_id']
                for row in rows
                if row.get('schedule_id') is not None
            }

            fixed_schedules = {
                obj.pk: obj
                for obj in PMPMachineSchedule.objects.select_for_update().filter(
                    pk__in=fixed_ids,
                    status=PMPMachineSchedule.Status.CONFIRMED,
                    task__demand__plan__process=plan.process,
                )
            }

            if set(fixed_schedules) != fixed_ids:
                raise ValueError('部分固定排程已不存在，請重新試排')

            # 固定排程必須保持原有位置及數量。
            for row in rows:
                schedule_id = row.get('schedule_id')
                if schedule_id is None:
                    continue

                schedule = fixed_schedules[schedule_id]

                if (
                    schedule.task_id != row['task_id']
                    or schedule.machine_text != row['machine_text']
                    or schedule.prod_date.isoformat() != row['prod_date']
                    or schedule.qty_int != int(row['qty_int'])
                    or schedule.sequence != int(row['sequence'])
                ):
                    raise ValueError(
                        f'固定排程 #{schedule_id} 已變更，請重新試排'
                    )

            # 批次載入所有 TASK。
            task_ids = {row['task_id'] for row in rows}
            tasks_by_id = {
                task.pk: task
                for task in PMPProcessTask.objects.filter(
                    pk__in=task_ids
                ).select_related('demand__plan')
            }

            if set(tasks_by_id) != task_ids:
                raise ValueError('部分加工任務已被刪除，請重新試排')

            # 清除同 PROCESS 舊的 DRAFT 排程。
            old_draft_schedules = list(
                PMPMachineSchedule.objects.select_for_update().filter(
                    status=PMPMachineSchedule.Status.DRAFT,
                    task__demand__plan__process=plan.process,
                )
            )

            if any(schedule.is_locked for schedule in old_draft_schedules):
                raise ValueError(
                    '此 PROCESS 存在已鎖定的 DRAFT 排程，請先解除鎖定'
                )

            if old_draft_schedules:
                PMPMachineSchedule.objects.filter(
                    pk__in=[schedule.pk for schedule in old_draft_schedules]
                ).delete()

            # 刪除所有舊的、非固定的 CONFIRMED 排程。
            # 固定排程 ID 不會被刪除。
            old_movable_schedules = PMPMachineSchedule.objects.select_for_update().filter(
                status=PMPMachineSchedule.Status.CONFIRMED,
                task__demand__plan__process=plan.process,
                task__demand__plan__status=PMPPlan.Status.CONFIRMED,
            ).exclude(
                pk__in=fixed_ids
            )

            old_movable_schedules.delete()

            # 將 Global Preview 的新結果全部重新寫入。
            for row in rows:
                schedule_id = row.get('schedule_id')

                # 固定排程保留原資料，不作任何修改。
                if schedule_id is not None:
                    continue

                PMPMachineSchedule.objects.create(
                    task_id=row['task_id'],
                    allocation_id=row['allocation_id'],
                    machine_text=row['machine_text'],
                    model_text=row['model_text'],
                    prod_date=parse_date(row['prod_date']),
                    sequence=int(row['sequence']),
                    qty_int=int(row['qty_int']),
                    production_minutes=int(row['production_minutes']),
                    changeover_minutes=int(row['changeover_minutes']),
                    status=PMPMachineSchedule.Status.CONFIRMED,
                )
            # 更新此 PROCESS 最新一次 Global APS Confirm 的 PLAN
            PMPPlan.objects.filter(
                process=plan.process
            ).exclude(
                pk=plan.pk
            ).update(
                global_aps_confirmed_at=None
            )

            plan.global_aps_confirmed_at = datetime.now()
            plan.save(update_fields=['global_aps_confirmed_at'])
        return JsonResponse(
            {'ok': True, 'message': '全局重新排程已確認並寫入。', 'target_plan_id': plan_id,
             'row_count': len(rows), })

    except PMPPlan.DoesNotExist:
        return _error(ValueError('找不到指定的 PLAN'))
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        return _error(exc)
@login_required
@require_GET
def pmp_global_machine_load(request):
    """Global machine load across all confirmed PMP plans."""
    try:
        date_from = parse_date(request.GET.get('date_from', ''))
        date_to = parse_date(request.GET.get('date_to', ''))
        process = (request.GET.get('process') or '').strip()

        qs = PMPMachineSchedule.objects.filter(status=PMPMachineSchedule.Status.CONFIRMED,
                                               task__demand__plan__status=PMPPlan.Status.CONFIRMED, )
        if date_from:
            qs = qs.filter(prod_date__gte=date_from)
        if date_to:
            qs = qs.filter(prod_date__lte=date_to)
        if process:
            qs = qs.filter(task__demand__plan__process=process)

        grouped = list(
            qs.values('task__demand__plan__process', 'machine_text', 'prod_date', ).annotate(
                production_minutes=Sum('production_minutes'),
                changeover_minutes=Sum('changeover_minutes'), qty_int=Sum('qty_int'), ).order_by(
                'task__demand__plan__process', 'prod_date', 'machine_text', ))

        calendar_cache = {}
        rows = []
        lock_pairs = set(PMPMachineDateLock.objects.filter(
            process__in={item['task__demand__plan__process'] for item in grouped},
            machine_text__in={item['machine_text'] for item in grouped},
            prod_date__in={item['prod_date'] for item in grouped},
            is_locked=True,
        ).values_list('process', 'machine_text', 'prod_date'))
        for item in grouped:
            day = item['prod_date']
            production = int(item['production_minutes'] or 0)
            changeover = int(item['changeover_minutes'] or 0)
            used = production + changeover
            capacity = _calendar_minutes(day, cache=calendar_cache)
            locked = (item['task__demand__plan__process'], item['machine_text'], day) in lock_pairs

            rows.append({'process': item['task__demand__plan__process'],
                         'machine_text': item['machine_text'], 'prod_date': day.isoformat(),
                         'production_minutes': production, 'changeover_minutes': changeover,
                         'used_minutes': used, 'capacity_minutes': capacity,
                         'load_percent': round(used * 100 / capacity, 1) if capacity else None,
                         'overload': used > capacity, 'is_locked': locked,
                         'qty_int': int(item['qty_int'] or 0), })

        return JsonResponse({'ok': True, 'rows': rows, 'count': len(rows), })
    except (ValueError, TypeError) as exc:
        return _error(exc)
@login_required
@require_GET
def pmp_machine_options(request):
    process = (request.GET.get('process') or '').strip()
    if not process:
        return JsonResponse({'ok': True, 'machines': []})

    machines = list(
        mc_list.objects.filter(
            type_text=process,
            is_active=True
        ).exclude(
            mc_name_text=''
        ).order_by('mc_name_text').values_list(
            'mc_name_text', flat=True
        ).distinct()
    )
    return JsonResponse({'ok': True, 'machines': machines})

@login_required
@require_GET
def pmp_machine_date_locks(request):
    """List global machine/date locks."""
    try:
        process = (request.GET.get('process') or '').strip()
        machine = (request.GET.get('machine_text') or '').strip()
        date_from = parse_date(request.GET.get('date_from', ''))
        date_to = parse_date(request.GET.get('date_to', ''))

        qs = PMPMachineDateLock.objects.filter(is_locked=True)#,prod_date__gte=date_from,prod_date__lte=date_to,)
        if date_from:
            qs = qs.filter(prod_date__gte=date_from)
        if date_to:
            qs = qs.filter(prod_date__lte=date_to)
        if process:
            qs = qs.filter(process=process)
        if machine and machine != 'ALL':
            qs = qs.filter(machine_text=machine)
        rows = [{'id': row.pk, 'process': row.process, 'machine_text': row.machine_text,
                 'prod_date': row.prod_date.isoformat(), 'is_locked': row.is_locked,
                 'note': row.note,
                 'locked_by': (row.locked_by.get_username() if row.locked_by else ''),
                 'locked_at': (row.locked_at.isoformat() if row.locked_at else None), } for row in
                qs.select_related('locked_by').order_by('process', 'machine_text', 'prod_date')]

        return JsonResponse({'ok': True, 'rows': rows, 'count': len(rows)})
    except (ValueError, TypeError) as exc:
        return _error(exc)
@login_required
@require_POST
def pmp_machine_date_lock_set(request):
    """Create, update or unlock one or all active machines for a process."""
    try:
        data = _json(request)
        process = str(data.get('process') or '').strip()
        machine = str(data.get('machine_text') or '').strip()
        date_from = parse_date(str(data.get('date_from') or ''))
        date_to = parse_date(str(data.get('date_to') or ''))
        is_locked = data.get('is_locked', True)
        note = str(data.get('note') or '').strip()

        if not process:
            raise ValueError('PROCESS 不可為空')
        if not machine:
            raise ValueError('MACHINE 不可為空')
        if not date_from or not date_to:
            raise ValueError('DATE FROM / DATE TO 格式錯誤')
        if date_from > date_to:
            raise ValueError('DATE FROM 不可晚於 DATE TO')
        if not isinstance(is_locked, bool):
            raise ValueError('is_locked 必須是 true 或 false')
        if len(note) > 200:
            raise ValueError('備註不可超過 200 字')

        if machine == 'ALL':
            machines = list(
                mc_list.objects.filter(
                    type_text=process,
                    is_active=True
                ).exclude(
                    mc_name_text=''
                ).values_list('mc_name_text', flat=True).distinct()
            )
        else:
            machines = list(
                mc_list.objects.filter(
                    type_text=process,
                    mc_name_text=machine,
                    is_active=True
                ).values_list('mc_name_text', flat=True).distinct()
            )

        if not machines:
            raise ValueError('找不到此 PROCESS 的有效 MACHINE')


        dates = []
        current_date = date_from
        while current_date <= date_to:
            dates.append(current_date)
            current_date += timedelta(days=1)

        with transaction.atomic():
            for machine_name in machines:
                for prod_date in dates:
                    row, created = PMPMachineDateLock.objects.select_for_update().get_or_create(
                        process=process,
                        machine_text=machine_name,
                        prod_date=prod_date,
                        defaults={
                            'is_locked': is_locked,
                            'note': note,
                            'locked_by': request.user,
                        },
                    )
                    if not created:
                        row.is_locked = is_locked
                        row.note = note
                        row.locked_by = request.user
                        row.save(update_fields=[
                            'is_locked', 'note', 'locked_by', 'locked_at'
                        ])

        return JsonResponse({
            'ok': True,
            'process': process,
            'machines': machines,
            'count': len(machines),
            'date_from': date_from.isoformat(),
            'date_to': date_to.isoformat(),
            'days': len(dates),
            'is_locked': is_locked,
        })


        return JsonResponse({
            'ok': True,
            'process': process,
            'machines': machines,
            'count': len(machines), 'date_from': date_from.isoformat(),
            'date_to': date_to.isoformat(),
            'is_locked': is_locked,
        })
    except (KeyError, ValueError, TypeError) as exc:
        return _error(exc)
@login_required
@require_GET
def pmp_global_aps_preview(request):
    """
    Read-only GLOBAL APS schedule preview.
    Returns confirmed machine schedules across confirmed PMP plans.
    """
    try:
        process = (request.GET.get('process') or '').strip()
        machine = (request.GET.get('machine_text') or '').strip()
        date_from_text = request.GET.get('date_from', '').strip()
        date_to_text = request.GET.get('date_to', '').strip()

        date_from = parse_date(date_from_text) if date_from_text else None
        date_to = parse_date(date_to_text) if date_to_text else None

        if date_from_text and not date_from:
            raise ValueError('DATE FROM 格式錯誤，請使用 YYYY-MM-DD')

        if date_to_text and not date_to:
            raise ValueError('DATE TO 格式錯誤，請使用 YYYY-MM-DD')

        if date_from and date_to and date_from > date_to:
            raise ValueError('DATE FROM 不可晚於 DATE TO')

        # 只讀取已確認 PLAN 的已確認設備排程
        qs = PMPMachineSchedule.objects.filter(status=PMPMachineSchedule.Status.CONFIRMED,
                                               task__demand__plan__status=PMPPlan.Status.CONFIRMED, ).select_related(
            'task__demand__plan', 'task__source_due__detail', )

        if process:
            qs = qs.filter(task__demand__plan__process=process)

        if date_from:
            qs = qs.filter(prod_date__gte=date_from)

        if date_to:
            qs = qs.filter(prod_date__lte=date_to)

        qs = qs.order_by('prod_date', 'machine_text', 'sequence', 'pk', )

        schedules = list(qs)

        # 一次取得所有設備／日期鎖定資料，避免逐筆查詢
        processes = {row.task.demand.plan.process for row in schedules}
        machines = {row.machine_text for row in schedules}
        dates = {row.prod_date for row in schedules}

        date_locks = []
        locked_pairs = set()

        if processes and machines:
            lock_qs = PMPMachineDateLock.objects.filter(process__in=processes,
                machine_text__in=machines, is_locked=True, )

            # 取得整個顯示日期範圍的 LOCK，不只查有排程的日期
            if date_from:
                lock_qs = lock_qs.filter(prod_date__gte=date_from)
            elif dates:
                lock_qs = lock_qs.filter(prod_date__gte=min(dates))

            if date_to:
                lock_qs = lock_qs.filter(prod_date__lte=date_to)
            elif dates:
                lock_qs = lock_qs.filter(prod_date__lte=max(dates))

            date_locks = [
                {'process': process, 'machine_text': machine, 'prod_date': prod_date.isoformat(), }
                for process, machine, prod_date in
                lock_qs.values_list('process', 'machine_text', 'prod_date')]

            locked_pairs = {(item['process'], item['machine_text'], parse_date(item['prod_date']))
                for item in date_locks}
        # GLOBAL GANTT 日期範圍及工廠日曆
        calendar_days = _calendar_span(
            [*dates, *[d for d in (date_from, date_to) if d]]
        )

        calendar = {
            day.isoformat(): _calendar_minutes(day)
            for day in calendar_days
        }

        calendar_details = _calendar_display(calendar_days)
        # 計算每台 MACHINE 每天的實際負荷
        machine_load_map = {}

        for schedule in schedules:
            key = (schedule.task.demand.plan.process, schedule.machine_text, schedule.prod_date)

            if key not in machine_load_map:
                machine_load_map[key] = {'process': schedule.task.demand.plan.process,
                    'machine_text': schedule.machine_text,
                    'prod_date': schedule.prod_date.isoformat(),
                    'used_minutes': 0,
                    'qty_int': 0,
                }

            item = machine_load_map[key]
            item['used_minutes'] += (
                int(schedule.production_minutes or 0)
                + int(schedule.changeover_minutes or 0)
            )
            item['qty_int'] += int(schedule.qty_int or 0)

        machine_load = []

        for item in machine_load_map.values():
            capacity = calendar.get(item['prod_date'], 0)
            used = item['used_minutes']

            machine_load.append({
                **item,
                'capacity_minutes': capacity,
                'remaining_minutes': max(0, capacity - used),
                'load_percent': round(used * 100 / capacity, 1)
                    if capacity else None,
                'overload': used > capacity,
            })
        rows = []

        for schedule in schedules:
            task = schedule.task
            demand = task.demand
            plan = demand.plan

            detail = (task.source_due.detail if task.source_due_id else None)

            global_locked = (plan.process, schedule.machine_text,
                             schedule.prod_date,) in locked_pairs

            is_locked = bool(schedule.is_locked or global_locked)

            rows.append({'schedule_id': schedule.pk, 'plan_id': plan.pk, 'plan_name': plan.name,
                         'process': plan.process, 'task_id': task.pk, 'source_sequence': task.source_sequence, 'wd': demand.work_order_no,
                         'style': demand.style_text,                 # GROUP
                'pcgroup': demand.pcgroup_text,
                'group': demand.group_text, # SOURCE DATE / DUE DATE：只顯示，不修改
                         # SOURCE DATE / DUE DATE：直接取自 PMPDemandDue
                         'source_date': (
                             task.source_due.source_date.isoformat() if task.source_due_id and task.source_due.source_date else ''),
                         'due_date': (
                             task.source_due.due_date.isoformat() if task.source_due_id and task.source_due.due_date else ''),

                         'mpo': detail.mpo_text if detail else '',
                         'cpo': detail.cpo_text if detail else '',
                         'col': detail.col_text if detail else '', 'part': task.part_no,
                         'size': task.size_text, 'model_text': schedule.model_text,
                         'machine_text': schedule.machine_text,
                         'prod_date': schedule.prod_date.isoformat(), 'sequence': schedule.sequence,
                         'qty_int': schedule.qty_int,
                         'production_minutes': schedule.production_minutes,
                         'changeover_minutes': schedule.changeover_minutes, 'is_locked': is_locked,
                         'schedule_locked': bool(schedule.is_locked),
                         'date_locked': global_locked, })

        # 每台設備可用的模具（供前端 hover 顯示）
        machine_models = {}
        for mc in (mc_list.objects.filter(type_text__in=processes, mc_name_text__in=machines)
                   .prefetch_related('model_text')):
            machine_models.setdefault(mc.mc_name_text, set()).update(
                m.name_text for m in mc.model_text.all())
        machine_models = {k: sorted(v) for k, v in machine_models.items()}

        # 各 PROCESS 所有「使用中」設備及其可用模具（供 Move / Split 彈窗選擇目標設備）
        process_machines = {}
        for mc in (mc_list.objects.filter(type_text__in=processes, is_active=True)
                   .prefetch_related('model_text')):
            process_machines.setdefault(mc.type_text, {})[mc.mc_name_text] = sorted(
                m.name_text for m in mc.model_text.all())

        return JsonResponse({'ok': True, 'rows': rows, 'count': len(rows),
                             'machine_models': machine_models,
                             'process_machines': process_machines,
                             'plan_count': len({row['plan_id'] for row in rows}),
                             'machine_count': len({row['machine_text'] for row in rows}),
                             'scheduled_qty': sum(row['qty_int'] for row in rows),
                             'locked_count': sum(1 for row in rows if row['is_locked']),'calendar': calendar,
'calendar_details': calendar_details,
'machine_load': machine_load,'date_locks': date_locks, })

    except (ValueError, TypeError) as exc:
        return _error(exc)
def _validate_global_move_source_order(schedule, target_date, move_qty):
    """驗證單筆移動／拆分後，該 SEQUENCE 與同 PLAN 前後順序的完成日期關係。"""
    task = schedule.task
    plan = task.demand.plan
    if not plan.source_order_date_required:
        return

    rows = list(
        PMPMachineSchedule.objects.filter(
            status=PMPMachineSchedule.Status.CONFIRMED,
            task__demand__plan=plan,
        ).select_related('task').values(
            'pk', 'task__source_sequence', 'prod_date',
        )
    )

    stage_finish = {}
    for row in rows:
        # 整筆移動時，舊日期不再屬於來源排程；拆分時原排程仍保留。
        if row['pk'] == schedule.pk and move_qty >= schedule.qty_int:
            continue
        sequence = row['task__source_sequence']
        stage_finish[sequence] = max(
            stage_finish.get(sequence, row['prod_date']),
            row['prod_date'],
        )

    current_finish = max(
        stage_finish.get(task.source_sequence, target_date),
        target_date,
    )
    stage_finish[task.source_sequence] = current_finish

    previous = [
        (sequence, finish) for sequence, finish in stage_finish.items()
        if sequence < task.source_sequence
    ]
    following = [
        (sequence, finish) for sequence, finish in stage_finish.items()
        if sequence > task.source_sequence
    ]

    previous_finish = max((finish for _, finish in previous), default=None)
    if previous_finish and current_finish < previous_finish:
        previous_sequence = max(
            sequence for sequence, finish in previous if finish == previous_finish
        )
        raise ValueError(
            f'SEQUENCE {task.source_sequence} 完成日期 {current_finish} '
            f'早於前一順序 SEQUENCE {previous_sequence} 的完成日期 {previous_finish}'
        )

    following_start = min((finish for _, finish in following), default=None)
    if following_start and current_finish > following_start:
        following_sequence = min(
            sequence for sequence, finish in following if finish == following_start
        )
        raise ValueError(
            f'SEQUENCE {task.source_sequence} 完成日期 {current_finish} '
            f'晚於後一順序 SEQUENCE {following_sequence} 的完成日期 {following_start}'
        )


@login_required
@require_POST
def pmp_global_move_preview(request):
    """GLOBAL GANTT 單筆 BAR 移動預覽；不寫入資料庫。"""
    try:
        data = _json(request)
        schedule_id = int(data.get('schedule_id') or 0)
        target_machine = str(data.get('machine_text') or '').strip()
        target_date = parse_date(str(data.get('prod_date') or ''))
        move_qty = int(data.get('qty_int') or 0)  # 0 / 未提供 = 整筆移動；小於原數量 = 拆分

        if not schedule_id:
            raise ValueError('缺少 schedule_id')
        if not target_machine:
            raise ValueError('請選擇目標設備')
        if not target_date:
            raise ValueError('目標日期格式錯誤')

        schedule = PMPMachineSchedule.objects.select_related('task__demand__plan',
                                                             'task__source_due',
                                                             'allocation', ).filter(pk=schedule_id,
                                                                                    status=PMPMachineSchedule.Status.CONFIRMED,
                                                                                    task__demand__plan__status=PMPPlan.Status.CONFIRMED, ).first()

        if schedule is None:
            raise ValueError('找不到已確認的排程')

        task = schedule.task
        plan = task.demand.plan
        process = plan.process

        if move_qty <= 0:
            move_qty = schedule.qty_int
        if move_qty > schedule.qty_int:
            raise ValueError(f'移動數量 {move_qty} 大於排程數量 {schedule.qty_int}')
        _validate_global_move_source_order(schedule, target_date, move_qty)
        is_split = move_qty < schedule.qty_int
        if is_split and schedule.machine_text == target_machine and schedule.prod_date == target_date:
            raise ValueError('拆分時目標設備及日期不可與原排程相同')

        if plan.is_locked:
            raise ValueError('PLAN 已鎖定，不可移動')

        if schedule.is_locked:
            raise ValueError(f'排程 #{schedule.pk} 已鎖定，不可移動')


        source_due = task.source_due

        earliest_start = (source_due.earliest_start_date if source_due else None) or plan.start_date

        if target_date < earliest_start:
            raise ValueError('目標日期早於允許的最早開工日期')

        if source_due and target_date > source_due.due_date:
            raise ValueError('目標日期已超過交期')

        if _calendar_minutes(target_date) <= 0:
            raise ValueError('目標日期不是有效工作日')

        if PMPMachineDateLock.objects.filter(process=process, machine_text=schedule.machine_text,
                                             prod_date=schedule.prod_date,
                                             is_locked=True, ).exists():
            raise ValueError('原設備日期已全局鎖定，不可移動')

        if PMPMachineDateLock.objects.filter(process=process, machine_text=target_machine,
                                             prod_date=target_date, is_locked=True, ).exists():
            raise ValueError('目標設備日期已全局鎖定')

        machine = mc_list.objects.filter(type_text=process,
                                         mc_name_text=target_machine, is_active=True).prefetch_related(
            'model_text').first()

        if machine is None:
            raise ValueError('目標設備不存在或不屬於目前 PROCESS')

        compatible_models = {item.name_text for item in machine.model_text.all()}

        if schedule.model_text not in compatible_models:
            raise ValueError(f'設備 {target_machine} 不支援 MODEL {schedule.model_text}')

        # 使用現有排程的加工及換模分鐘核算目標日期產能。
        # 取得目標設備當日排程，並帶入 TASK 供重新計算加工時間。
        target_rows = list(
            PMPMachineSchedule.objects.filter(status=PMPMachineSchedule.Status.CONFIRMED,
                                              task__demand__plan__status=PMPPlan.Status.CONFIRMED,
                                              task__demand__plan__process=process,
                                              machine_text=target_machine,
                                              prod_date=target_date, ).exclude(
                pk=schedule.pk, ).select_related('task', ).order_by('sequence', 'pk', ))

        target_sequence = max((row.sequence for row in target_rows), default=0, ) + 1

        # 轉成 GLOBAL APS 共用產能計算格式。
        capacity_rows = [{'schedule_id': row.pk, 'machine_text': row.machine_text,
                          'prod_date': row.prod_date.isoformat(), 'sequence': row.sequence,
                          'qty_int': row.qty_int, 'model_text': row.model_text,
                          'production_minutes': row.production_minutes, '_task': row.task, } for row
                         in target_rows]

        # 把正在移動的 BAR 放到目標設備日期的最後位置。
        capacity_rows.append({'schedule_id': schedule.pk, 'machine_text': target_machine,
                              'prod_date': target_date.isoformat(), 'sequence': target_sequence,
                              'qty_int': move_qty, 'model_text': schedule.model_text,
                              'production_minutes': _minutes(move_qty, task.takt_seconds,),
                              '_task': task, })

        compatible = {target_machine: compatible_models, }

        changeover_minutes = int(Decimal(plan.mold_change_hours) * 60)

        capacity = _global_machine_day_capacity(process, target_machine, target_date, capacity_rows,
                                                compatible, changeover_minutes, )

        if capacity.get('over_capacity_minutes', 0):
            raise ValueError(f'目標設備 {target_machine} {target_date} 產能不足，'
                             f'超出 {capacity["over_capacity_minutes"]} 分鐘')

        production_minutes = _minutes(move_qty, task.takt_seconds, )

        required_minutes = (capacity['used_minutes'])

        capacity_minutes = capacity['available_minutes']
        used_minutes = capacity['used_minutes']
        remaining_minutes = capacity['remaining_minutes']

        target_sequence = max((row.sequence for row in target_rows), default=0, ) + 1

        preview = {'schedule_id': schedule.pk, 'plan_id': plan.pk, 'task_id': task.pk,
                   'process': process, 'source_sequence': task.source_sequence, 'model_text': schedule.model_text,
                   'qty_int': move_qty, 'source_qty_int': schedule.qty_int, 'is_split': is_split,
                   'old_machine': schedule.machine_text,
                   'old_date': schedule.prod_date.isoformat(), 'old_sequence': schedule.sequence,
                   'new_machine': target_machine, 'new_date': target_date.isoformat(),
                   'new_sequence': target_sequence, 'production_minutes': production_minutes,
                   'changeover_minutes': int(schedule.changeover_minutes or 0),
                   'capacity_minutes': capacity_minutes, 'used_minutes': used_minutes,
                   'remaining_minutes': remaining_minutes, 'target_snapshot': [
                {'id': row.pk, 'machine_text': row.machine_text,
                 'prod_date': row.prod_date.isoformat(), 'sequence': row.sequence,
                 'qty_int': row.qty_int, 'model_text': row.model_text, } for row in target_rows], }

        preview['preview_token'] = signing.dumps(preview, salt='pmp-global-move', compress=True, )

        preview['ok'] = True
        preview['message'] = '移動預覽完成，尚未寫入資料庫。'

        return JsonResponse(preview)

    except (ValueError, TypeError, KeyError,) as exc:
        return _error(exc)
@login_required
@require_POST
def pmp_global_move_confirm(request):
    """確認 GLOBAL GANTT 單筆 BAR 移動；重新驗證後才寫入資料庫。"""
    try:
        data = _json(request)
        token = str(data.get('preview_token') or '').strip()
        if not token:
            raise ValueError('缺少移動預覽 Token')

        try:
            preview = signing.loads(token, salt='pmp-global-move', max_age=900, )
        except signing.BadSignature:
            raise ValueError('預覽 Token 無效或已過期，請重新預覽')

        schedule_id = int(preview.get('schedule_id') or 0)
        plan_id = int(preview.get('plan_id') or 0)
        target_machine = str(preview.get('new_machine') or '').strip()
        target_date = parse_date(str(preview.get('new_date') or ''))

        if not schedule_id or not plan_id or not target_machine or not target_date:
            raise ValueError('預覽資料不完整，請重新預覽')

        with (transaction.atomic()):
            # 先鎖定 PLAN，避免確認期間 PLAN 狀態被修改。
            plan = PMPPlan.objects.select_for_update().filter(pk=plan_id,
                                                              status=PMPPlan.Status.CONFIRMED,
                                                              ).first()

            if plan is None:
                raise ValueError('PLAN 不存在或已不是 CONFIRMED')

            if plan.is_locked:
                raise ValueError('PLAN 已鎖定，不可移動')

            schedule = PMPMachineSchedule.objects.select_for_update().select_related(
                'task__demand__plan', 'task__source_due', ).filter(pk=schedule_id,
                                                                   task__demand__plan=plan,
                                                                   status=PMPMachineSchedule.Status.CONFIRMED, ).first()

            if schedule is None:
                raise ValueError('原始排程不存在或已被修改')

            task = schedule.task
            process = plan.process

            # 確認來源 BAR 與預覽時完全一致。
            if (schedule.is_locked or task.pk != preview.get('task_id') or process != preview.get(
                    'process') or schedule.machine_text != preview.get(
                'old_machine') or schedule.prod_date.isoformat() != preview.get(
                'old_date') or schedule.sequence != preview.get(
                'old_sequence') or schedule.model_text != preview.get(
                'model_text') or schedule.qty_int != preview.get(
                'source_qty_int', preview.get('qty_int'))):
                raise ValueError('原始排程已變動或已鎖定，請重新預覽')

            move_qty = int(preview.get('qty_int') or schedule.qty_int)
            if move_qty <= 0 or move_qty > schedule.qty_int:
                raise ValueError('移動數量無效，請重新預覽')
            _validate_global_move_source_order(schedule, target_date, move_qty)
            is_split = move_qty < schedule.qty_int
            if is_split and schedule.machine_text == target_machine and schedule.prod_date == target_date:
                raise ValueError('拆分時目標設備及日期不可與原排程相同')

            source_due = task.source_due
            earliest_start = (source_due.earliest_start_date if source_due else None) or plan.start_date

            if target_date < earliest_start:
                raise ValueError('目標日期早於允許的最早開工日期')

            if source_due and target_date > source_due.due_date:
                raise ValueError('目標日期已超過交期')

            if _calendar_minutes(target_date) <= 0:
                raise ValueError('目標日期不是有效工作日')

            # 原設備日期及目標設備日期都不可處於全局鎖定狀態。
            locked_dates = PMPMachineDateLock.objects.filter(process=process, is_locked=True, )

            if locked_dates.filter(machine_text=schedule.machine_text,
                                   prod_date=schedule.prod_date, ).exists():
                raise ValueError('原設備日期已全局鎖定')

            if locked_dates.filter(machine_text=target_machine, prod_date=target_date, ).exists():
                raise ValueError('目標設備日期已全局鎖定')

            machine = mc_list.objects.select_for_update().filter(type_text=process,
                mc_name_text=target_machine, is_active=True).prefetch_related('model_text').first()

            if machine is None:
                raise ValueError('目標設備不存在或不屬於目前 PROCESS')

            compatible_models = {item.name_text for item in machine.model_text.all()}

            if schedule.model_text not in compatible_models:
                raise ValueError(f'設備 {target_machine} 不支援 MODEL {schedule.model_text}')

            # 鎖定並重新讀取目標設備當日排程。
            target_rows = list(PMPMachineSchedule.objects.select_for_update().filter(
                status=PMPMachineSchedule.Status.CONFIRMED,
                task__demand__plan__status=PMPPlan.Status.CONFIRMED,
                task__demand__plan__process=process, machine_text=target_machine,
                prod_date=target_date, ).exclude(pk=schedule.pk, ).select_related(
                'task', ).order_by('sequence', 'pk', ))

            # 比對預覽時的目標排程快照，防止使用過期預覽。
            current_snapshot = [{'id': row.pk, 'machine_text': row.machine_text,
                                 'prod_date': row.prod_date.isoformat(), 'sequence': row.sequence,
                                 'qty_int': row.qty_int, 'model_text': row.model_text, } for row in
                                target_rows]

            if current_snapshot != preview.get('target_snapshot'):
                raise ValueError('目標設備排程已變動，請重新預覽')

            target_sequence = max((row.sequence for row in target_rows), default=0, ) + 1

            if target_sequence > 32767:
                raise ValueError('目標設備排序序號已超出欄位上限')

            capacity_rows = [{'schedule_id': row.pk, 'machine_text': row.machine_text,
                              'prod_date': row.prod_date.isoformat(), 'sequence': row.sequence,
                              'qty_int': row.qty_int, 'model_text': row.model_text,
                              'production_minutes': row.production_minutes, '_task': row.task, } for
                             row in target_rows]

            capacity_rows.append({'schedule_id': schedule.pk, 'machine_text': target_machine,
                                  'prod_date': target_date.isoformat(), 'sequence': target_sequence,
                                  'qty_int': move_qty, 'model_text': schedule.model_text,
                                  'production_minutes': _minutes(move_qty,
                                                                 task.takt_seconds, ),
                                  '_task': task, })

            changeover_minutes = int(Decimal(plan.mold_change_hours) * 60)

            capacity = _global_machine_day_capacity(process, target_machine, target_date,
                                                    capacity_rows,
                                                    {target_machine: compatible_models},
                                                    changeover_minutes, )

            if capacity.get('over_capacity_minutes', 0):
                raise ValueError(f'目標設備產能不足，超出 '
                                 f'{capacity["over_capacity_minutes"]} 分鐘')

            # 重新計算移動後的加工及換模時間。
            production_minutes = _minutes(move_qty, task.takt_seconds, )

            last_model = (target_rows[-1].model_text if target_rows else None)

            actual_changeover = (
                changeover_minutes if last_model is not None and last_model !=
                                      schedule.model_text else 0)

            # 全部驗證通過，才正式更新 BAR。
            if is_split:
                # 拆分：原 BAR 保留剩餘數量，另建一筆新 BAR 放到目標設備日期。
                remain_qty = schedule.qty_int - move_qty
                schedule.qty_int = remain_qty
                schedule.production_minutes = _minutes(remain_qty, task.takt_seconds, )
                schedule.save(update_fields=['qty_int', 'production_minutes', ])
                schedule = PMPMachineSchedule.objects.create(
                    task=task, allocation_id=schedule.allocation_id,
                    machine_text=target_machine, model_text=schedule.model_text,
                    prod_date=target_date, sequence=target_sequence, qty_int=move_qty,
                    production_minutes=production_minutes, changeover_minutes=actual_changeover,
                    status=PMPMachineSchedule.Status.CONFIRMED, )
            else:
                schedule.machine_text = target_machine
                schedule.prod_date = target_date
                schedule.sequence = target_sequence
                schedule.production_minutes = production_minutes
                schedule.changeover_minutes = actual_changeover

                schedule.save(
                    update_fields=['machine_text', 'prod_date', 'sequence', 'production_minutes',
                                   'changeover_minutes', ])

        return JsonResponse({'ok': True, 'message': 'BAR 已成功拆分並移動' if is_split else 'BAR 已成功移動', 'schedule_id': schedule.pk,
                             'machine_text': target_machine, 'prod_date': target_date.isoformat(),
                             'sequence': target_sequence, })

    except (ValueError, TypeError, KeyError, PMPPlan.DoesNotExist,
            PMPMachineSchedule.DoesNotExist,) as exc:
        return _error(exc)

@login_required
@require_GET
def pmp_global_daily_matrix(request):
    """直接從 PMPMachineSchedule 讀取全局 Daily Matrix。"""
    try:
        process = (request.GET.get('process') or '').strip()
        if not process:
            raise ValueError('缺少 PROCESS')

        date_from_text = (request.GET.get('date_from') or '').strip()
        date_to_text = (request.GET.get('date_to') or '').strip()

        date_from = parse_date(date_from_text) if date_from_text else None
        date_to = parse_date(date_to_text) if date_to_text else None

        if date_from_text and date_from is None:
            raise ValueError('DATE FROM 格式錯誤')

        if date_to_text and date_to is None:
            raise ValueError('DATE TO 格式錯誤')

        if date_from and date_to and date_from > date_to:
            raise ValueError('DATE FROM 不可晚於 DATE TO')

        # 找出此 PROCESS 最新一次 Global APS Confirm 的目標 PLAN。
        latest_plan = PMPPlan.objects.filter(
            process=process,
            global_aps_confirmed_at__isnull=False,
        ).order_by(
            '-global_aps_confirmed_at',
            '-pk',
        ).first()

        # 已確認 PLAN 的正式排程。
        schedule_filter = Q(
            status=PMPMachineSchedule.Status.CONFIRMED,
            task__demand__plan__status=PMPPlan.Status.CONFIRMED,
        )

        # 最新 Global APS PLAN 的 DRAFT 排程也要顯示。
        if latest_plan:
            schedule_filter |= Q(
                status=PMPMachineSchedule.Status.DRAFT,
                task__demand__plan=latest_plan,
            )

        schedules = PMPMachineSchedule.objects.filter(
            task__demand__plan__process=process,
        ).filter(
            schedule_filter,
        ).select_related(
            'task',
            'task__demand',
            'task__demand__plan',
            'task__source_due__detail',
        )

        if date_from:
            schedules = schedules.filter(prod_date__gte=date_from)

        if date_to:
            schedules = schedules.filter(prod_date__lte=date_to)

        schedules = schedules.order_by(
            'prod_date',
            'machine_text',
            'model_text',
            'sequence',
            'pk',
        )

        # 取得目前 PROCESS 的設備日期鎖定資料。
        machine_names = set(
            schedules.values_list('machine_text', flat=True)
        )

        locked_pairs = set()
        if machine_names:
            locked_pairs = set(
                PMPMachineDateLock.objects.filter(
                    process=process,
                    is_locked=True,
                    machine_text__in=machine_names,
                ).values_list(
                    'machine_text',
                    'prod_date',
                )
            )

        rows = []

        for item in schedules:
            task = item.task
            demand = task.demand
            plan = demand.plan

            detail = (
                task.source_due.detail
                if task.source_due_id and task.source_due.detail_id
                else None
            )

            date_locked = (
                item.machine_text,
                item.prod_date,
            ) in locked_pairs

            rows.append({
                'id': item.pk,
                'schedule_id': item.pk,
                'process': process,
                'plan_id': plan.pk,
                'plan_name': plan.name,
                'wd': demand.work_order_no,
                'style': demand.style_text,
                'group': demand.group_text,          # ACTUAL GROUP
                'pcgroup': demand.pcgroup_text,      # PC GROUP
                'mpo': detail.mpo_text if detail else '',
                'cpo': detail.cpo_text if detail else '',
                'col': detail.col_text if detail else '',
                'task_id': task.pk,
                'part': task.part_no,
                'size': task.size_text,
                'model_text': item.model_text,
                'machine_text': item.machine_text,
                'prod_date': item.prod_date.isoformat(),
                'sequence': item.sequence,
                'qty_int': item.qty_int,
                'production_minutes': item.production_minutes,
                'changeover_minutes': item.changeover_minutes,
                'is_locked': item.is_locked,
                'schedule_locked': item.is_locked,
                'date_locked': date_locked,
            })

        return JsonResponse({
            'ok': True,
            'process': process,
            'confirmed': bool(latest_plan or rows),
            'confirmed_at': (
                latest_plan.global_aps_confirmed_at.isoformat()
                if latest_plan else None
            ),
            'latest_plan_id': latest_plan.pk if latest_plan else None,
            'latest_plan_name': latest_plan.name if latest_plan else '',
            'rows': rows,
            'count': len(rows),
            'scheduled_qty': sum(row['qty_int'] for row in rows),
        })

    except (ValueError, TypeError) as exc:
        return _error(exc)