import pandas as pd
from datetime import datetime, timedelta
import numpy as np
import uuid, random
from django.utils import timezone
from itertools import cycle


# 配置類
class Config:
    HOLIDAYS = frozenset(["2025-03-08", "2025-03-09"])
    DAILY_HOURS = 9
    MOLD_CHANGE_HOURS = 4
    po_data = []
    task_data = []
    machines_data = []
    mc_plan_data = []


# 排除周日和節假日
def is_workday(date, holidays):
    return date.weekday() < 6 and date not in holidays


# 獲取下一個工作日
def get_next_workday(date, holidays):
    next_date = date
    while not is_workday(next_date, holidays):
        next_date += timedelta(days=1)
    return next_date


# 計算每日機器產能
def calculate_machine_capacity(takt, hours_available):
    return int((hours_available * 3600) / takt)


# 檢查機器是否支援模具
def get_available_machines(model, machines_data):
    dedicated_machines = []
    universal_machines = []
    for _, row in machines_data.iterrows():
        machine = row['Machine']
        supported_models = row['MODEL']
        if not supported_models:
            universal_machines.append(machine)
        elif model in supported_models:
            dedicated_machines.append(machine)
    if not dedicated_machines and not universal_machines:
        print(f"警告：MODEL {model} 無可用機器，檢查 machines_data 配置。")
    return dedicated_machines, universal_machines


# 任務分配函數
def schedule_tasks():
    subtasks = []
    model_first_machine = {}
    machine_load_balancer = {m: 0 for m in Config.machines_data['Machine']}
    pk_daily_allocated = {pk: {} for pk in Config.po_data.index}
    machine_load = {row['Machine']: 0 for _, row in Config.machines_data.iterrows()}
    machine_current_model = {row['Machine']: None for _, row in Config.machines_data.iterrows()}
    machine_mold_changes = {row['Machine']: {} for _, row in Config.machines_data.iterrows()}
    mold_change_applied = {row['Machine']: {} for _, row in Config.machines_data.iterrows()}
    cumulative_qty = {pk: 0 for pk in Config.po_data.index}   #po 的 pk

    # print(machine_load_balancer)
    # print(pk_daily_allocated)
    # print(machine_load)
    # print(machine_current_model)
    # print(machine_mold_changes)
    # print(machine_load_balancer)
    # print(mold_change_applied)
    # print(cumulative_qty)
    # print('end..........................................................')
    # 優化初始化
    all_machines = Config.machines_data['Machine'].tolist()
    start_dates = pd.to_datetime(Config.po_data['START DATE'])
    early_days = pd.to_timedelta(Config.po_data['EARLYDAY_INT'], unit='D')
    min_date = (start_dates - early_days).min().date()  #最早上线期
    # 不要加7天
    max_date = max(Config.po_data['DUE DATE']) #+ timedelta(days=7)  #最晚结束期，有没有计算节假日？
    # MODIFIED START: 確保 workdays 和 machine_occupied_hours_df 使用 datetime.date
    workdays = pd.date_range(start=min_date, end=max_date, freq='D')  #可以生产的每一天
    workdays = [d.date() for d in workdays if is_workday(d.date(), Config.HOLIDAYS)]

    #每台机器每个工作天
    machine_occupied_hours_df = pd.DataFrame({
        'Machine': [m for m in all_machines for _ in workdays],
        'Date': workdays * len(all_machines),
        'Hours': 0.0
    })
    # MODIFIED END


    # 原有機器計劃
    for _, row in Config.mc_plan_data.iterrows():
        machine = row['mc_text']
        date = pd.to_datetime(row['prod_date']).date()
        hours_used = row['hours_float']
        model = row['model_text']
        qty = row['qty_int']
        if pd.isna(date):
            continue
        machine_load[machine] = machine_load.get(machine, 0) + qty
        machine_current_model[machine] = model
        mask = (machine_occupied_hours_df['Machine'] == machine) & (machine_occupied_hours_df['Date'] == date)
        if mask.any():
            machine_occupied_hours_df.loc[mask, 'Hours'] += hours_used

    print(machine_load)  #已有的机器
    print(machine_current_model)  #当前使用的MODEL
    print(machine_occupied_hours_df)   #已经占用的小时
    print('.................................................................')
    pk_model_tasks = {}
    for pk in Config.po_data.index:
        pk_tasks = Config.task_data[Config.task_data['parent_id'] == pk].copy()
        for model in pk_tasks['MODEL'].unique():
            model_tasks = pk_tasks[pk_tasks['MODEL'] == model]
            model_tasks = model_tasks.sort_values(by='priority', ascending=True)
            if not model_tasks.empty:
                pk_model_tasks[(pk, model)] = model_tasks

    print(f'pk_model_tasks:{pk_model_tasks}')
    # 為每個 SIZE 計算原計劃日期，考慮 DAILY DEMAND 約束
    size_schedules = {pk: {} for pk in Config.po_data.index}
    today = pd.to_datetime(datetime.today()).date()
    for pk in Config.po_data.index:
        print('task pk',pk)
        pk_tasks = Config.task_data[Config.task_data['parent_id'] == pk]
        #這裏要改成按實際的周計劃
        daily_demand = Config.po_data.loc[pk, 'DAILY DEMAND']
        ##############################################################################
        early_days = int(Config.po_data.loc[pk, 'EARLYDAY_INT'])
        start_date = Config.po_data.loc[pk, 'START DATE']
        size_priority = pk_tasks[['SIZE', 'priority']].drop_duplicates().sort_values(by='priority')
        ##############################################################################

        scheduled_quantities_by_date = {}
        cum_qty = 0
        #每个SIZE 进行分配
        for i, size in enumerate(size_priority['SIZE']):
            size_tasks = pk_tasks[pk_tasks['SIZE'] == size]
            total_qty = size_tasks['QTY'].sum()
            # days_needed = int(np.ceil(total_qty / daily_demand))
            original_dates = []
            quantities = []
            remaining_qty = total_qty
            # Determine the start date for the current size
            if i == 0:
                current_date = get_next_workday(start_date, Config.HOLIDAYS)
            else:
                days_offset = int(np.floor(cum_qty / daily_demand))
                current_date = start_date
                for _ in range(days_offset):
                    current_date = get_next_workday(current_date + timedelta(days=1), Config.HOLIDAYS)

            original_dates = []
            quantities = []
            # remaining_qty = total_qty
            #current_date = size_start_date
            # 沒有考慮混碼的情況
            while remaining_qty > 0:
                current_date = get_next_workday(current_date, Config.HOLIDAYS)  # Get the next workday
                #size_start_date = get_next_workday(size_start_date, holidays)
                qty_for_day = min(remaining_qty, daily_demand)
                # Check if adding this quantity exceeds the daily demand
                scheduled_qty_on_date = scheduled_quantities_by_date.get(current_date, 0)
                if scheduled_qty_on_date + qty_for_day > daily_demand:
                    qty_to_add = daily_demand - scheduled_qty_on_date
                    if qty_to_add > 0:
                        original_dates.append(current_date)
                        quantities.append(qty_to_add)
                        remaining_qty -= qty_to_add
                        scheduled_quantities_by_date[current_date] = daily_demand
                    current_date = get_next_workday(current_date + timedelta(days=1), Config.HOLIDAYS)
                    continue

                if is_workday(current_date, Config.HOLIDAYS):
                    original_dates.append(current_date)
                    quantities.append(qty_for_day)
                    remaining_qty -= qty_for_day

                scheduled_quantities_by_date[
                    current_date] = scheduled_qty_on_date + qty_for_day if current_date in scheduled_quantities_by_date else qty_for_day
                current_date += timedelta(days=1)

            earliest_date = max(min(original_dates) - timedelta(days=early_days), today) if original_dates else max(
                start_date, today)
            size_schedules[pk][size] = {'original_dates': original_dates, 'quantities': quantities,
                                        'earliest_date': earliest_date}
            cum_qty += total_qty
            print(
                f"PK {pk}, SIZE {size}: 原計劃日期 {original_dates}, 數量：{quantities},提前 {early_days} 天後最早日期 {earliest_date}")

    # 到上面，都是对的

    current_date = min(d['earliest_date'] for pk in size_schedules for d in size_schedules[pk].values())
    max_due_date = max(Config.po_data['DUE DATE']) #+ timedelta(days=7)

    # 按MODEL 一直循环，填满每一天，当转SIZE，有产能的第一天，有问题
    while current_date <= max_due_date and any(not pk_model_tasks[(pk, model)].empty for (pk, model) in pk_model_tasks):
        if not is_workday(current_date, Config.HOLIDAYS):
            current_date += timedelta(days=1)
            continue
        pk_model_scores = []
        for (pk, model) in pk_model_tasks:
            if pk_model_tasks[(pk, model)].empty:
                continue
            size = pk_model_tasks[(pk, model)]['SIZE'].iloc[0]
            earliest_date = size_schedules[pk][size]['earliest_date']
            original_dates = size_schedules[pk][size]['original_dates']
            if current_date < earliest_date or current_date > max(original_dates):
                continue
            pk_model_scores.append((pk, model))
        pk_model_scores.sort(key=lambda x: (
        pk_model_tasks[x]['priority'].min(), size_schedules[x[0]][pk_model_tasks[x]['SIZE'].iloc[0]]['earliest_date']))
        print(f"pk_model_scores:{pk_model_scores} 參與評分的明細")

        # 以下混码有问题
        # 每日總量追蹤
        daily_total_allocated = {pk: 0 for pk in Config.po_data.index}

        for pk, model in pk_model_scores:
            if pk_model_tasks[(pk, model)].empty:
                continue

            size = pk_model_tasks[(pk, model)]['SIZE'].iloc[0]
            daily_demand = Config.po_data.loc[pk, 'DAILY DEMAND']
            original_dates = size_schedules[pk][size]['original_dates']
            quantities = size_schedules[pk][size]['quantities']

            remaining_tasks = pk_model_tasks[(pk, model)]

            for _, task_row in remaining_tasks.iterrows():
                task_pk = task_row['PK']
                size = task_row['SIZE']
                qty = task_row['QTY']
                takt = task_row['TAKT']
                due_date = task_row['DUE DATE']
                group = task_row['GROUP']
                style = task_row['STYLE']
                podetail_id = task_row['PK']

                remaining_qty_needed = qty
                if remaining_qty_needed <= 0:
                    continue

                task_id = f"{pk}_{size}_{current_date.strftime('%Y%m%d')}"
                dedicated_machines, universal_machines = get_available_machines(model, Config.machines_data)
                machines_to_use = []
                machines_to_use.extend(sorted(
                    dedicated_machines,
                    key=lambda m: (
                        0 if machine_current_model[m] == model else 1,
                        machine_load_balancer.get(m, 0)
                    )
                ))
                if model in model_first_machine:
                    first_machine = model_first_machine[model]
                    if first_machine in universal_machines:
                        machines_to_use.append(first_machine)
                        universal_machines.remove(first_machine)
                if universal_machines:
                    available_universal = sorted(
                        universal_machines,
                        key=lambda m: (
                            0 if machine_current_model[m] == model else 1,
                            machine_load_balancer.get(m, 0),
                            -machine_occupied_hours_df[
                                (machine_occupied_hours_df['Machine'] == m) &
                                (machine_occupied_hours_df['Date'] == current_date)
                                ]['Hours'].iloc[0] if (
                                    (machine_occupied_hours_df['Machine'] == m) &
                                    (machine_occupied_hours_df['Date'] == current_date)
                            ).any() else 0
                        )
                    )
                    machines_to_use.append(available_universal[0])
                    universal_machines.remove(available_universal[0])
                    machines_to_use.extend(universal_machines)
                print(f"可以使用的機器（排序後）:{machines_to_use}，MODEL: {model}")

                if machines_to_use:
                    # 計算當天剩餘可分配量
                    remaining_qty_for_day = min(remaining_qty_needed, daily_demand - daily_total_allocated[pk])
                    # 已經定死了每一天的產量，前面定位有問題，沒考慮到一天兩個SIZE
                    if current_date in original_dates:
                        try:
                            #idx = original_dates.index(current_date)
                            #可能不存在这一天
                            idx = size_schedules[pk][size]['original_dates'].index(current_date)
                            # 这里错了，用到了上一个SIZE
                            #remaining_qty_for_day = min(remaining_qty_for_day, quantities[idx])
                            #!!!!!!!!!!!
                            remaining_qty_for_day = min(remaining_qty_for_day, size_schedules[pk][size]['quantities'][idx])
                            #quantities = size_schedules[pk][size]['quantities']
                            #original_dates = size_schedules[pk][size]['original_dates']
                        except:
                            print(f"當天 {current_date} 已達 当天产能限制，跳過 SIZE {size}")
                            continue

                    if remaining_qty_for_day <= 0:
                        print(f"當天 {current_date} 已達 DAILY DEMAND 限制，跳過 SIZE {size}")
                        continue

                    assigned_model_machines = [
                        m for m in machine_current_model
                        if machine_current_model[m] == model and m in machines_to_use and
                           (machine_occupied_hours_df[
                                (machine_occupied_hours_df['Machine'] == m) &
                                (machine_occupied_hours_df['Date'] == current_date)
                                ]['Hours'].iloc[0] < Config.DAILY_HOURS)
                    ]
                    if assigned_model_machines:
                        machines_to_use = [assigned_model_machines[0]]
                        print(f"限制：{current_date} 僅使用 {machines_to_use} 分配 MODEL {model}")

                    for machine in machines_to_use:
                        if 'unavailable_dates' in Config.machines_data.columns and current_date.strftime('%Y-%m-%d') in \
                                Config.machines_data[Config.machines_data['Machine'] == machine][
                                    'unavailable_dates'].iloc[0]:
                            print(f"機器 {machine} 在 {current_date} 不可用，跳過。")
                            continue
                        mask = (machine_occupied_hours_df['Machine'] == machine) & (
                                machine_occupied_hours_df['Date'] == current_date)
                        if not mask.any():
                            print(
                                f"錯誤：機器 {machine} 在 {current_date} 無佔用記錄，跳過分配（任務：{task_id}, SIZE: {size}, MODEL: {model}）。")
                            continue
                        occupied_hours = machine_occupied_hours_df.loc[mask, 'Hours'].iloc[0]
                        hours_available = Config.DAILY_HOURS - occupied_hours
                        mold_change = machine_current_model[machine] != model and machine_current_model[
                            machine] is not None
                        if mold_change:
                            if not mold_change_applied[machine].get(current_date, False):
                                hours_available -= Config.MOLD_CHANGE_HOURS
                                mold_change_applied[machine][current_date] = True
                            machine_mold_changes[machine][current_date] = machine_mold_changes[machine].get(
                                current_date, 0) + 1
                            # print(f"模具更換：{machine} 在 {current_date} 從 {machine_current_model[machine]} 切換到 {model}")
                        machine_capacity = calculate_machine_capacity(takt, hours_available)
                        # print(f"機器 {machine} 可用產能：{machine_capacity} pcs")
                        machine_qty = min(remaining_qty_for_day, daily_demand, machine_capacity)

                        if machine_qty <= 0:
                            print(f"機器 {machine} 在 {current_date} 產能不足（machine_qty={machine_qty}），嘗試其他機器。")
                            continue

                        if model not in model_first_machine and machine in universal_machines:
                            model_first_machine[model] = machine
                            print(f"記錄：{machine} 首次使用 MODEL {model} 在 {current_date}")

                        cumulative_qty[pk] += machine_qty
                        days_needed = int(np.ceil(cumulative_qty[pk] / daily_demand))
                        target_date = Config.po_data.loc[pk, 'START DATE'] + timedelta(days=days_needed)

                        machine_hours = (machine_qty * takt) / 3600
                        if mold_change:
                            machine_hours += Config.MOLD_CHANGE_HOURS

                        subtasks.append({
                            'PK': task_pk,
                            'parent_id': pk,
                            'podetail_id': podetail_id,
                            'GROUP': group,
                            'STYLE': style,
                            'SIZE': size,
                            'QTY': machine_qty,
                            'Date': current_date,
                            'Assigned Machines': [machine],
                            'Task ID': task_id,
                            'DUE DATE': due_date,
                            'Hours Used': machine_hours,
                            'TAKT': takt,
                            'MODEL': model,
                            'Target Date': target_date
                        })
                        machine_load[machine] = machine_load.get(machine, 0) + machine_qty
                        machine_load_balancer[machine] = machine_load_balancer.get(machine, 0) + machine_qty
                        machine_current_model[machine] = model
                        mask = (machine_occupied_hours_df['Machine'] == machine) & (
                                machine_occupied_hours_df['Date'] == current_date)
                        machine_occupied_hours_df.loc[mask, 'Hours'] += min(machine_hours,
                                                                            Config.DAILY_HOURS - occupied_hours)
                        print(
                            f"分配任務：{task_id} 到 {machine} 在 {current_date}，MODEL: {model}，SIZE: {size}，QTY: {machine_qty}")

                        remaining_qty_for_day -= machine_qty
                        remaining_qty_needed -= machine_qty
                        daily_total_allocated[pk] += machine_qty
                        if remaining_qty_for_day <= 0:
                            break

                    pk_daily_allocated[pk][current_date] = pk_daily_allocated[pk].get(current_date, 0) + (
                                qty - remaining_qty_needed)
                    pk_model_tasks[(pk, model)].loc[pk_model_tasks[(pk, model)]['PK'] == task_pk, 'QTY'] -= (
                                qty - remaining_qty_needed)
                    if pk_model_tasks[(pk, model)].loc[pk_model_tasks[(pk, model)]['PK'] == task_pk, 'QTY'].iloc[
                        0] <= 0:
                        pk_model_tasks[(pk, model)] = pk_model_tasks[(pk, model)][
                            pk_model_tasks[(pk, model)]['PK'] != task_pk]
                    if remaining_qty_needed > 0:
                        break
                else:
                    print(f"錯誤：PK {pk} 的 {group} {style}（SIZE: {size}, MODEL: {model}）在 {current_date} 無可用機器，跳過分配。")

        current_date += timedelta(days=1)

    subtasks_df = pd.DataFrame(subtasks)
    if subtasks_df.empty:
        print("錯誤：無法生成子任務。")
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    # 驗證 QTY 總和
    for pk in Config.po_data.index:
        expected_qty = Config.task_data[Config.task_data['parent_id'] == pk]['QTY'].sum()
        actual_qty = subtasks_df[subtasks_df['parent_id'] == pk]['QTY'].sum()
        if expected_qty != actual_qty:
            print(f"錯誤：PK {pk} 的總分配量 {actual_qty} pcs 不等於預期 {expected_qty} pcs。")

    # 原有邏輯（results_df 和 machine_schedule_df 生成）
    min_date = subtasks_df['Date'].min()
    max_date = subtasks_df['DUE DATE'].max()
    all_dates = pd.date_range(start=min_date, end=max_date, freq='D')
    workdays = [d.date() for d in all_dates if is_workday(d.date(), Config.HOLIDAYS)]

    machine_schedules = []
    for _, row in Config.mc_plan_data.iterrows():
        machine = row['mc_text']
        date = pd.to_datetime(row['prod_date']).date()
        if pd.isna(date):
            print(f"警告：mc_plan 記錄的 prod_date 無效：{row}")
            continue
        if date in workdays:
            machine_schedules.append({
                'Machine': machine,
                'Date': date,
                'Task ID': row['task_id'],
                'PK': row['podetail_id'] or '',
                'parent_id': row['pomaster_id'] or '',
                'podetail_id': row['podetail_id'] or '',
                'GROUP': row['group_text'],
                'STYLE': row['style_text'],
                'SIZE': row['size_text'],
                'MODEL': row['model_text'],
                'QTY': row['qty_int'],
                'Hours Used': row['hours_float'],
                'Idle Hours': row['idle_float'],
                'Mold_Change': False,
                'Previous_Model': None
            })

    machine_availability = {row['Machine']: subtasks_df['Date'].min() for _, row in Config.machines_data.iterrows()}
    results = []

    for pk in subtasks_df['parent_id'].unique():
        pk_subtasks = subtasks_df[subtasks_df['parent_id'] == pk]
        for size in pk_subtasks['SIZE'].unique():
            size_subtasks = pk_subtasks[pk_subtasks['SIZE'] == size].sort_values(by='Date')
            for _, row in size_subtasks.iterrows():
                task_pk = row['PK']
                qty = row['QTY']
                machines = row['Assigned Machines']
                date = row['Date']
                task_id = row['Task ID']
                due_date = row['DUE DATE']
                hours_used = row['Hours Used']
                takt = row['TAKT']
                model = row['MODEL']
                group = row['GROUP']
                style = row['STYLE']
                podetail_id = row['podetail_id']
                target_date = row['Target Date']

                start_times = []
                end_times = []
                assigned_machines = []
                remaining_qty = qty

                if not machines:
                    print(f"警告：任務 {task_id}（PK: {task_pk}, parent_id: {pk}, MODEL: {model}）未分配機器。")
                    continue

                for machine in machines:
                    if remaining_qty <= 0:
                        break
                    start_date = Config.po_data.loc[pk, 'START DATE']
                    early_days = int(Config.po_data.loc[pk, 'EARLYDAY_INT'])
                    earliest_date = size_schedules[pk][size]['earliest_date']
                    start_time = get_next_workday(max(machine_availability[machine], date, earliest_date),
                                                  Config.HOLIDAYS)
                    mask = (machine_occupied_hours_df['Machine'] == machine) & (
                                machine_occupied_hours_df['Date'] == start_time)
                    if not mask.any():
                        print(f"錯誤：機器 {machine} 在 {start_time} 無佔用記錄，跳過分配（任務：{task_id}, SIZE: {size}, MODEL: {model}）。")
                        continue
                    occupied_hours = machine_occupied_hours_df.loc[mask, 'Hours'].iloc[0]
                    hours_available = Config.DAILY_HOURS - occupied_hours
                    mold_change = machine_current_model[machine] != model and machine_current_model[machine] is not None
                    if mold_change:
                        if not mold_change_applied[machine].get(start_time, False):
                            hours_available -= Config.MOLD_CHANGE_HOURS
                            mold_change_applied[machine][start_time] = True
                    machine_capacity = calculate_machine_capacity(takt, hours_available)

                    machine_hours = (qty * takt) / 3600
                    if mold_change:
                        machine_hours += Config.MOLD_CHANGE_HOURS

                    machine_schedules.append({
                        'Machine': machine,
                        'Date': date,
                        'Task ID': task_id,
                        'PK': task_pk,
                        'parent_id': pk,
                        'podetail_id': podetail_id,
                        'GROUP': group,
                        'STYLE': style,
                        'SIZE': size,
                        'MODEL': model,
                        'QTY': row['QTY'],
                        'Hours Used': min(machine_hours, Config.DAILY_HOURS),
                        'Idle Hours': max(Config.DAILY_HOURS - machine_hours, 0),
                        'Mold_Change': mold_change,
                        'Previous_Model': machine_current_model[machine] if mold_change else None
                    })
                    print(f"更新機器排程：{machine} 在 {date} 分配任務 {task_id}（MODEL: {model}, SIZE: {size}, QTY: {row['QTY']}）")

                    days_needed = int(np.ceil(machine_hours / Config.DAILY_HOURS))
                    end_time = start_time + timedelta(days=days_needed)
                    end_time = get_next_workday(end_time, Config.HOLIDAYS)

                    assigned_machines.append(machine)
                    start_times.append(start_time)
                    end_times.append(end_time)
                    machine_availability[machine] = end_time
                    machine_current_model[machine] = model
                    remaining_qty -= row['QTY']
                    mask = (machine_occupied_hours_df['Machine'] == machine) & (
                                machine_occupied_hours_df['Date'] == start_time)
                    machine_occupied_hours_df.loc[mask, 'Hours'] += min(machine_hours,
                                                                        Config.DAILY_HOURS - occupied_hours)

                if start_times:
                    results.append({
                        'Task ID': task_id,
                        'PK': task_pk,
                        'parent_id': pk,
                        'podetail_id': podetail_id,
                        'GROUP': group,
                        'STYLE': style,
                        'SIZE': size,
                        'QTY': qty,
                        'Date': date,
                        'Assigned Machines': ','.join(assigned_machines),
                        'Start Time': min(start_times),
                        'End Time': max(end_times),
                        'DUE DATE': due_date,
                        'Hours Used': min(hours_used, Config.DAILY_HOURS),
                        'MODEL': model,
                        'Target Date': target_date
                    })

    results_df = pd.DataFrame(results)
    machine_schedule_df = pd.DataFrame(machine_schedules)
    if results_df.empty:
        print("錯誤：無法生成排單結果。")
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    if machine_schedule_df.empty:
        print("錯誤：機器排程數據為空，無法生成 Machine_Schedule。")
        return results_df, pd.DataFrame(), pd.DataFrame()

    pivot_df = machine_schedule_df[machine_schedule_df['QTY'] > 0].pivot_table(
        index=['Machine', 'Task ID', 'STYLE', 'SIZE', 'MODEL'],
        columns='Date',
        values='QTY',
        fill_value='',
        aggfunc='sum'
    ).reset_index()
    pivot_df['總計'] = pivot_df.iloc[:, 5:].sum(axis=1, numeric_only=True)

    # results_df['Start Time'] = results_df['Start Time']
    # results_df['End Time'] = results_df['End Time']
    # results_df['Date'] = results_df['Date']
    # results_df['DUE DATE'] = results_df['DUE DATE']
    # results_df['Target Date'] = results_df['Target Date']
    # machine_schedule_df['Date'] = machine_schedule_df['Date']

    late_tasks = results_df[pd.to_datetime(results_df['End Time']) > pd.to_datetime(results_df['DUE DATE'])]
    if not late_tasks.empty:
        print("\n以下任務未能在 DUE DATE 前完成：")
        print(late_tasks[['Task ID', 'PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE', 'End Time', 'DUE DATE']].to_string(
            index=False))
        late_tasks = late_tasks.copy()
    else:
        print("\n所有任務均在 DUE DATE 前完成。")

    for machine, changes in machine_mold_changes.items():
        total_changes = sum(changes.values())
        if total_changes > 0:
            print(f"\n機器 {machine} 模具更換次數：{total_changes}")
            for date, count in changes.items():
                print(f"  {date.strftime('%Y-%m-%d')}：{count} 次")

    for size in results_df['SIZE'].unique():
        total_qty = results_df[results_df['SIZE'] == size]['QTY'].sum()
        expected_qty = Config.task_data[Config.task_data['SIZE'] == size]['QTY'].iloc[0]
        print(f"SIZE {size} 總分配量：{total_qty} pcs，預期：{expected_qty} pcs")

    # 移除時區處理，保持 DateField 兼容性
    for df in [results_df, machine_schedule_df]:
        for col in ['Date', 'Start Time', 'End Time', 'DUE DATE', 'Target Date']:
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], errors='coerce').dt.date

    return results_df, machine_schedule_df, late_tasks


# 計算總工期
def get_duration(results_df):
    if results_df.empty:
        return 0
    duration = (pd.to_datetime(results_df['End Time']).max() - pd.to_datetime(results_df['Start Time']).min()).days
    print(f"\n總工期：{duration} 天")
    return duration


# 主程序
def APS_POCKET(**kwargs):
    if kwargs:
        Config.DAILY_HOURS = kwargs.get("DAILY_HOURS", 9)
        Config.MOLD_CHANGE_HOURS = kwargs.get("MOLD_CHANGE_HOURS", 4)
        Config.HOLIDAYS = kwargs.get("HOLIDAYS", [])
        Config.po_data = kwargs.get("PODATA", [])
        Config.task_data = kwargs.get("TASKDATA", [])
        Config.machines_data = kwargs.get("MCDATA", [])
        Config.mc_plan_data = kwargs.get("MCPLAN", [])

    Config.po_data = Config.po_data[[
        'PK', 'GROUP', 'STYLE', 'START DATE', 'DUE DATE', 'EARLYDAY_INT', 'TAKT', 'DAILY DEMAND'
    ]].dropna(subset=['PK']).copy()
    if 'PK' not in Config.po_data.columns:
        Config.po_data['PK'] = [str(uuid.uuid4()) for _ in range(len(Config.po_data))]
    #print(f"PO 工作表欄名：{Config.po_data.columns.tolist()}")

    Config.po_data['START DATE'] = pd.to_datetime(Config.po_data['START DATE']).dt.date
    Config.po_data['DUE DATE'] = pd.to_datetime(Config.po_data['DUE DATE']).dt.date

    invalid_dates = Config.po_data[Config.po_data[['START DATE', 'DUE DATE']].isna().any(axis=1)]
    if not invalid_dates.empty:
        print(f"錯誤：以下 PK 的 START DATE 或 DUE DATE 無效：\n{invalid_dates[['PK', 'START DATE', 'DUE DATE']].to_string()}")
        exit()

    invalid_early_days = Config.po_data[Config.po_data['EARLYDAY_INT'].isna() | (Config.po_data['EARLYDAY_INT'] < 0)]
    if not invalid_early_days.empty:
        print(f"錯誤：以下 PK 的 EARLYDAY_INT 無效：\n{invalid_early_days[['PK', 'EARLYDAY_INT']].to_string()}")
        exit()
    Config.po_data['EARLYDAY_INT'] = Config.po_data['EARLYDAY_INT'].astype(np.int32).apply(int)

    Config.task_data = Config.task_data[
        ['PK', 'parent_id', 'GROUP', 'priority', 'STYLE', 'SIZE', 'MODEL', 'QTY']].dropna(
        subset=['PK', 'parent_id', 'SIZE', 'QTY']).copy()
    if 'PK' not in Config.task_data.columns:
        Config.task_data['PK'] = [str(uuid.uuid4()) for _ in range(len(Config.task_data))]
    if 'parent_id' not in Config.task_data.columns:
        Config.task_data = Config.task_data.merge(Config.po_data[['GROUP', 'STYLE', 'PK']], on=['GROUP', 'STYLE'],
                                                  how='left',
                                                  suffixes=('', '_po'))
        Config.task_data['parent_id'] = Config.task_data['PK_po']
        Config.task_data = Config.task_data.drop(columns=['PK_po'])
    #print(f"TASK 工作表欄名：{Config.task_data.columns.tolist()}")

    invalid_models = Config.task_data[Config.task_data['MODEL'].isna()]
    if not invalid_models.empty:
        print(
            f"錯誤：以下任務的 MODEL 無效：\n{invalid_models[['PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE']].to_string(index=False)}")
        exit()

    Config.machines_data = Config.machines_data[['Machine', 'MODEL']].dropna(subset=['Machine']).copy()
    Config.machines_data['MODEL'] = Config.machines_data['MODEL'].fillna('').apply(lambda x: x.split(',') if x else [])
    #print(f"Machines 工作表欄名：{Config.machines_data.columns.tolist()}")

    Config.mc_plan_data = Config.mc_plan_data[[
        'pomaster_id', 'podetail_id', 'mc_text', 'prod_date', 'task_id', 'group_text',
        'style_text', 'size_text', 'model_text', 'qty_int', 'hours_float', 'idle_float'
    ]].copy()
    Config.mc_plan_data['prod_date'] = pd.to_datetime(Config.mc_plan_data['prod_date']).dt.date
    #print(f"mc_plan 工作表欄名：{Config.mc_plan_data.columns.tolist()}")

    holidays = Config.HOLIDAYS
    holidays = pd.DataFrame(holidays).get('Holiday', pd.Series([])).dropna().apply(
        lambda x: pd.to_datetime(x, errors='coerce', origin='1899-12-30', unit='D').date() if isinstance(x, (
        int, float)) else pd.to_datetime(x, errors='coerce').date()
    ).dropna().tolist()

    Config.po_data.set_index('PK', inplace=True)

    Config.task_data = Config.task_data.merge(
        Config.po_data[['START DATE', 'DUE DATE', 'TAKT', 'DAILY DEMAND']].reset_index(),
        left_on='parent_id',
        right_on='PK',
        how='left',
        suffixes=('', '_po')
    )
    Config.task_data = Config.task_data.rename(columns={
        'START DATE': 'START DATE',
        'DUE DATE': 'DUE DATE',
        'TAKT': 'TAKT',
        'DAILY DEMAND': 'DAILY DEMAND'
    }).drop(columns=['PK_po'])

    invalid_tasks = Config.task_data[
        Config.task_data[['START DATE', 'DUE DATE', 'TAKT', 'DAILY DEMAND']].isnull().any(axis=1)]
    if not invalid_tasks.empty:
        print(
            f"警告：以下任務缺少 START DATE, DUE DATE, TAKT 或 DAILY DEMAND：\n{invalid_tasks[['PK', 'GROUP', 'STYLE', 'SIZE']].to_string(index=False)}")
        exit()

    for pk, task_group in Config.task_data.groupby('parent_id'):
        total_qty = task_group['QTY'].sum()
        start_date = task_group['START DATE'].min()
        due_date = task_group['DUE DATE'].min()
        daily_qty = task_group['DAILY DEMAND'].iloc[0]
        early_days = int(Config.po_data.loc[pk, 'EARLYDAY_INT'])
        earliest_start = start_date - timedelta(days=early_days)
        earliest_start = max(earliest_start, pd.to_datetime('2025-05-06').date())
        #需要多少天
        days_needed = int(np.ceil(total_qty / daily_qty))
        available_days = sum(
            is_workday(d, Config.HOLIDAYS) for d in pd.date_range(start=earliest_start, end=due_date, freq='D'))
        #货期内是否满足
        if days_needed > available_days:
            group = task_group['GROUP'].iloc[0]
            style = task_group['STYLE'].iloc[0]
            print(f"警告：PK {pk} 的 {group} {style} 任務（{total_qty} 件）無法在 {due_date.strftime('%Y-%m-%d')} 前完成，"
                  f"需要 {days_needed} 個工作日，僅有 {available_days} 個工作日可用（考慮提前 {early_days} 天）。")

    results_df, machine_schedule_df, late_tasks_df = schedule_tasks()
    #计算总工期
    duration = get_duration(results_df)

    print("\n=== 生產計劃 ===")
    if not results_df.empty:
        print(results_df[
                  ['Task ID', 'PK', 'parent_id', 'GROUP', 'STYLE', 'SIZE', 'MODEL', 'QTY', 'Date', 'Target Date',
                   'Assigned Machines',
                   'Start Time', 'End Time', 'DUE DATE', 'Hours Used']].to_string(index=False))
    print("\n=== 機器安排計劃 ===")
    if not machine_schedule_df.empty:
        print(machine_schedule_df[
                  ['Machine', 'Date', 'Task ID', 'PK', 'parent_id', 'podetail_id', 'GROUP', 'STYLE', 'SIZE', 'MODEL',
                   'QTY',
                   'Hours Used', 'Idle Hours', 'Mold_Change', 'Previous_Model']].to_string(index=False))
    else:
        print("錯誤：機器安排計劃為空，請檢查機器分配邏輯。")

    return results_df, machine_schedule_df, late_tasks_df


if __name__ == "__main__":
    APS_POCKET()
